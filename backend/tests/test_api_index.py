import json
from pathlib import Path

from fastapi.testclient import TestClient

from agentboard.app import create_app
from agentboard.config import Settings


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _project(tmp_path: Path) -> Path:
    root = tmp_path / "demo-project"
    _write(
        root / "packages/network/src/swagger/order/swagger.json",
        json.dumps(
            {
                "paths": {
                    "/order/list": {
                        "get": {
                            "operationId": "listOrders",
                            "summary": "订单列表",
                            "tags": ["订单"],
                        }
                    },
                    "/order/unused": {
                        "get": {
                            "operationId": "unusedOrders",
                            "summary": "没有页面调用的接口",
                            "tags": ["订单"],
                        }
                    },
                }
            }
        ),
    )
    _write(
        root / "packages/network/src/services/order/OrderApi.ts",
        """
export class OrderApi extends HttpClient {
  /**
   * @name ListOrders
   * @summary 订单列表
   * @request GET:/order/list
   */
  listOrders = (query) => this.request({ path: '/order/list', method: 'GET' });
}
""",
    )
    _write(
        root / "packages/network/src/services/order/index.ts",
        """
export class OrderClient {
  get order() {
    return this.factory.create(OrderApi);
  }
}
""",
    )
    _write(
        root / "apps/demo/src/config/network.ts",
        """
import { OrderClient } from '@bw-web/network/services/order/index';
export const orderClient = new OrderClient('http://localhost');
""",
    )
    _write(
        root / "apps/demo/src/api/order.ts",
        """
import { orderClient } from '@/config/network';
const orderApi = orderClient.order;
export const fetchOrders = async (query: unknown) => {
  const res = await orderApi.listOrders(query);
  return res.data ?? [];
};
""",
    )
    _write(
        root / "apps/demo/src/pages/orders/index.tsx",
        """
import { fetchOrders } from '@/api';
export default function Orders() {
  return <div onClick={() => fetchOrders({})}>orders</div>;
}
""",
    )
    _write(
        root / "apps/demo/src/store/app/actions.ts",
        """
import { fetchOrders } from '@/api';
export const createAppActions = () => ({
  login: async () => {
    await fetchOrders({});
  },
});
""",
    )
    _write(
        root / "apps/demo/src/pages/login/index.tsx",
        """
import { useAppStore } from '@/store/app';
const login = useAppStore((state) => state.login);
export default function Login() {
  return <div onClick={login}>login</div>;
}
""",
    )
    _write(
        root / "apps/demo/src/router/useRoutes.tsx",
        """
import { lazy } from 'react';
import { withPageTranslation } from '@bw-web/i18n';
const Pages = {
  Orders: withPageTranslation(lazy(() => import('@/pages/orders')), 'orders'),
  Login: withPageTranslation(lazy(() => import('@/pages/login')), 'login'),
};
export const routes = [
  { path: '/orders', element: <Pages.Orders /> },
  { path: '/login', element: <Pages.Login /> },
];
""",
    )
    return root


def _app(tmp_path: Path):
    root = _project(tmp_path)
    settings = Settings(home=tmp_path / "home")
    settings.add_project(str(root), "demo")
    app = create_app(settings)
    client = TestClient(app, headers={"x-agentboard-token": settings.token})
    return app, settings, client


def test_api_index_scan_maps_endpoint_to_page(tmp_path: Path):
    app, settings, client = _app(tmp_path)
    project_id = settings.active_project_id

    config = client.get("/api/kb/api-index/config", params={"projectId": project_id})
    assert config.status_code == 200, config.text
    assert config.json()["config"]["enabled"] is True
    assert "apps/*/src/api" in config.json()["config"]["apiDirs"]

    scanned = client.post(
        "/api/kb/api-index/scan",
        json={"projectId": project_id},
    )
    assert scanned.status_code == 200, scanned.text
    stats = scanned.json()["stats"]
    assert stats["endpoints"] >= 1
    assert stats["edges"] >= 1

    result = client.get(
        "/api/kb/api-index/search",
        params={"projectId": project_id, "q": "order/list"},
    )
    assert result.status_code == 200, result.text
    endpoints = result.json()["endpoints"]
    assert endpoints
    endpoint = endpoints[0]
    assert endpoint["method"] == "GET"
    assert endpoint["path"] == "/order/list"
    assert endpoint["summary"] == "订单列表"
    pages = endpoint["pages"]
    assert any(page["routePath"] == "/orders" for page in pages)
    assert any(page["pageFile"].endswith("pages/orders/index.tsx") for page in pages)
    assert any(page["routePath"] == "/login" for page in pages)
    assert any(page["evidence"] == "store action login" for page in pages)

    gateway = app.state.api_index.lookup(
        project_id,
        "/api/base/order/list",
        method="GET",
        with_pages=True,
    )
    assert gateway["endpoints"]
    assert gateway["endpoints"][0]["path"] == "/order/list"

    pasted = client.get(
        "/api/kb/api-index/search",
        params={
            "projectId": project_id,
            "q": "GET http://localhost:3010/api/order/list?page=1",
        },
    )
    assert pasted.status_code == 200, pasted.text
    assert any(item["path"] == "/order/list" for item in pasted.json()["endpoints"])

    visible = client.get(
        "/api/kb/api-index/search",
        params={"projectId": project_id, "q": "order"},
    ).json()["endpoints"]
    assert all(item["path"] != "/order/unused" for item in visible)
    assert all(item["pageCount"] > 0 for item in visible)

    all_endpoints = client.get(
        "/api/kb/api-index/search",
        params={"projectId": project_id, "q": "order", "withPages": "false"},
    ).json()["endpoints"]
    assert any(item["path"] == "/order/unused" for item in all_endpoints)


def test_api_index_config_round_trip(tmp_path: Path):
    _, settings, client = _app(tmp_path)
    project_id = settings.active_project_id

    saved = client.put(
        "/api/kb/api-index/config",
        json={
            "projectId": project_id,
            "config": {
                "enabled": True,
                "autoScan": False,
                "apiDirs": ["apps/demo/src/api"],
                "pageDirs": ["apps/demo/src/pages"],
                "serviceDirs": ["packages/network/src/services"],
                "swaggerDirs": ["packages/network/src/swagger"],
                "routerFiles": ["apps/demo/src/router/*.tsx"],
                "exclude": ["node_modules"],
            },
        },
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["config"]["autoScan"] is False
    assert saved.json()["config"]["apiDirs"] == ["apps/demo/src/api"]

    fetched = client.get("/api/kb/api-index/config", params={"projectId": project_id})
    assert fetched.status_code == 200
    assert fetched.json()["config"]["autoScan"] is False
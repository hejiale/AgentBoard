import json
from pathlib import Path

from fastapi.testclient import TestClient

from agentboard.app import create_app
from agentboard.config import Settings
from agentboard.services.api_diagnose import extract_hints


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
                    }
                }
            }
        ),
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
        root / "apps/demo/src/router/useRoutes.tsx",
        """
import { lazy } from 'react';
import { withPageTranslation } from '@bw-web/i18n';
const Pages = {
  Orders: withPageTranslation(lazy(() => import('@/pages/orders')), 'orders'),
};
export const routes = [
  { path: '/orders', element: <Pages.Orders /> },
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


def test_extract_hints_from_network_text():
    hints = extract_hints(
        "Request URL: http://localhost:3010/api/developApp/createApp?x=1\n"
        "Request Method: POST\n"
        "Status Code: 500 Internal Server Error"
    )
    assert hints["method"] == "POST"
    assert "/developApp/createApp" in hints["paths"]
    assert hints["status"] == 500

    noisy = extract_hints(
        "Request URL: http://localhost:3010/api/order/list\n"
        "RequestMethod:GEt\n"
        "StatusCode:5ooInternalServerError"
    )
    assert noisy["method"] == "GET"
    assert noisy["status"] == 500
    assert "/order/list" in noisy["paths"]

    curl = extract_hints(
        "curl 'http://10.0.10.77:1001/api/base/baseUser/login' \\\n"
        "  -H 'Referer: http://localhost:3010/' \\\n"
        "  --data-raw '{\"loginName\":\"4343\"}'"
    )
    assert curl["method"] == "POST"
    assert curl["paths"] == ["/base/baseUser/login"]
    assert curl["status"] is None


def test_text_diagnosis_matches_api_page(tmp_path: Path):
    _, settings, client = _app(tmp_path)
    project_id = settings.active_project_id
    scanned = client.post("/api/kb/api-index/scan", json={"projectId": project_id})
    assert scanned.status_code == 200, scanned.text

    response = client.post(
        "/api/kb/ocr/diagnose",
        json={
            "projectId": project_id,
            "text": (
                "Request URL: http://localhost:3010/api/order/list\n"
                "Request Method: GET\n"
                "Status Code: 500 Internal Server Error"
            ),
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["hints"]["method"] == "GET"
    assert "/order/list" in data["hints"]["paths"]
    assert data["hints"]["status"] == 500
    assert data["endpoints"]
    endpoint = data["endpoints"][0]
    assert endpoint["path"] == "/order/list"
    assert endpoint["pages"][0]["routePath"] == "/orders"
    assert "HTTP 500" in data["diagnosis"]["summary"]
    assert "对应页面" in data["markdown"]


def test_ocr_rejects_invalid_base64(tmp_path: Path):
    _, settings, client = _app(tmp_path)
    response = client.post(
        "/api/kb/ocr/diagnose",
        json={
            "projectId": settings.active_project_id,
            "imageBase64": "not-a-valid-image",
            "filename": "error.png",
        },
    )
    assert response.status_code == 400
    assert "base64" in response.json()["detail"].lower()


def test_ocr_result_can_be_saved_as_note(tmp_path: Path):
    _, settings, client = _app(tmp_path)
    project_id = settings.active_project_id

    saved = client.post(
        "/api/kb/ocr/save",
        json={
            "projectId": project_id,
            "markdown": "# 截图接口排查\n\nPOST /order/list → /orders",
        },
    )
    assert saved.status_code == 200, saved.text
    note = saved.json()["note"]
    assert note["standalone"] is True
    assert note["documentId"].startswith("note:")

    document = client.get(f"/api/kb/documents/{note['documentId']}")
    assert document.status_code == 200, document.text
    assert "截图接口排查" in document.json()["document"]["content"]
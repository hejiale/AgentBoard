import { Component, type ErrorInfo, type ReactNode } from 'react';
import { Button, Result, Typography } from 'antd';

interface Props {
  children: ReactNode;
  resetKey?: string;
  onOpenLogs?: () => void;
}

interface State {
  error: Error | null;
  info: string;
  copied: boolean;
}

export default class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null, info: '', copied: false };

  static getDerivedStateFromError(error: Error): Partial<State> {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('AgentBoard render error', error, info.componentStack);
    this.setState({ info: info.componentStack ?? '' });
  }

  componentDidUpdate(prev: Props) {
    if (prev.resetKey !== this.props.resetKey && this.state.error) {
      this.setState({ error: null, info: '', copied: false });
    }
  }

  private copy = async () => {
    const { error, info } = this.state;
    if (!error) return;
    const text = `${error.name}: ${error.message}\n\n${info}`;
    try {
      await navigator.clipboard.writeText(text);
      this.setState({ copied: true });
      window.setTimeout(() => this.setState({ copied: false }), 1500);
    } catch {
      // clipboard may be unavailable; the stack is still visible below
    }
  };

  render() {
    const { error, info, copied } = this.state;
    if (!error) return this.props.children;

    return (
      <Result
        status="error"
        title="页面渲染出错"
        subTitle={error.message || '未知错误'}
        extra={[
          <Button key="retry" type="primary" onClick={() => this.setState({ error: null, info: '' })}>
            重试
          </Button>,
          <Button key="copy" onClick={this.copy}>
            {copied ? '已复制' : '复制错误'}
          </Button>,
          this.props.onOpenLogs ? (
            <Button key="logs" onClick={this.props.onOpenLogs}>
              打开日志
            </Button>
          ) : null,
          <Button key="reload" onClick={() => window.location.reload()}>
            重新加载
          </Button>,
        ].filter(Boolean)}
      >
        <Typography.Paragraph className="!mb-0">
          <pre className="ab-code max-h-[320px] overflow-auto whitespace-pre-wrap break-all rounded-lg border border-line bg-white/60 p-3 text-[11px]">
            {info || error.stack || '没有更多堆栈信息'}
          </pre>
        </Typography.Paragraph>
      </Result>
    );
  }
}
import { Component, type ErrorInfo, type ReactNode } from 'react';

interface Props {
  /** Tiêu đề card để thông báo lỗi nằm đúng chỗ của card đó. */
  title?: string;
  /** Ghi đè nội dung lỗi (mặc định: thẻ card với thông báo tiếng Việt). */
  fallback?: (error: Error, retry: () => void) => ReactNode;
  children: ReactNode;
}

interface State {
  error?: Error;
}

/**
 * Chặn lỗi render/hiệu ứng của một nhánh React: nhánh đó hiện thông báo trong khung của nó,
 * phần còn lại của trang vẫn chạy. Lỗi luôn được ghi ra console để dò.
 */
export class ErrorBoundary extends Component<Props, State> {
  state: State = {};

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error(`[ErrorBoundary${this.props.title ? `: ${this.props.title}` : ''}]`, error, info.componentStack);
  }

  retry = () => this.setState({ error: undefined });

  render() {
    const { error } = this.state;
    if (!error) return this.props.children;
    if (this.props.fallback) return this.props.fallback(error, this.retry);
    return (
      <section className="card" role="alert">
        {this.props.title && (
          <header className="card-head">
            <h2>{this.props.title}</h2>
          </header>
        )}
        <p className="error">Không vẽ được biểu đồ này.</p>
        <p className="muted">Các biểu đồ khác vẫn dùng được. Chi tiết lỗi đã ghi ở console của trình duyệt.</p>
        <button type="button" className="btn-ghost" onClick={this.retry}>
          Thử lại
        </button>
      </section>
    );
  }
}

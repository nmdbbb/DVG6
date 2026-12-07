import { useState, type FormEvent } from 'react';
import { Navigate, useLocation, useNavigate } from 'react-router-dom';
import { ApiError, apiLogin, type Role } from '../api/client';
import { ThemeToggle } from '../components/ThemeToggle';
import { useAuth } from '../lib/auth';
import { canAccess, homeFor, ROLE_LABEL } from '../lib/permissions';

const CHOICES: { role: Role; subtitle: string }[] = [
  { role: 'doctor', subtitle: 'Tra cứu triệu chứng sau tiêm' },
  { role: 'admin', subtitle: 'Pipeline, chất lượng dữ liệu, mô hình' },
];

function messageOf(e: unknown, role: Role): string {
  if (e instanceof ApiError) {
    if (e.status === 401) return 'Sai tài khoản hoặc mật khẩu';
    if (e.status === 403) return `Tài khoản này không có quyền vai ${ROLE_LABEL[role]}`;
    return e.message;
  }
  return 'Không kết nối được máy chủ. Thử lại sau.';
}

export function Login() {
  const { session, login } = useAuth();
  const navigate = useNavigate();
  const { state } = useLocation();
  const from = state?.from as { pathname?: string; search?: string } | undefined;
  const destination = (selectedRole: Role) => from?.pathname && canAccess(selectedRole, from.pathname)
    ? { pathname: from.pathname, search: typeof from.search === 'string' ? from.search : '' }
    : homeFor(selectedRole);
  const [role, setRole] = useState<Role>();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);

  if (session) return <Navigate to={destination(session.role)} replace />;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!role) return;
    setBusy(true);
    setError(undefined);
    try {
      const r = await apiLogin({ username: username.trim(), password, role });
      login(r);
      navigate(destination(r.role), { replace: true });
    } catch (err) {
      setError(messageOf(err, role));
      setPassword('');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="login">
      <ThemeToggle className="theme-toggle-corner" />
      <h1>Đăng nhập</h1>
      {!role ? (
        <>
          <p className="muted">Chọn vai trò để tiếp tục.</p>
          <div className="role-cards">
            {CHOICES.map((c) => (
              <button key={c.role} type="button" className="role-card" onClick={() => setRole(c.role)}>
                <strong>{ROLE_LABEL[c.role]}</strong>
                <span>{c.subtitle}</span>
              </button>
            ))}
          </div>
        </>
      ) : (
        <form className="card login-form" onSubmit={submit}>
          <p>
            Vai trò: <strong>{ROLE_LABEL[role]}</strong>
          </p>
          <label htmlFor="username">Tên đăng nhập</label>
          <input
            id="username"
            autoComplete="username"
            autoFocus
            required
            value={username}
            onChange={(e) => setUsername(e.target.value)}
          />
          <label htmlFor="password">Mật khẩu</label>
          <input
            id="password"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          <div className="login-actions">
            <button type="submit" disabled={busy}>
              {busy ? 'Đang đăng nhập…' : 'Đăng nhập'}
            </button>
            <button
              type="button"
              className="link"
              onClick={() => {
                setRole(undefined);
                setError(undefined);
                setPassword('');
              }}
            >
              Quay lại chọn vai
            </button>
          </div>
        </form>
      )}
    </div>
  );
}

import { Link } from 'react-router-dom';
import { useAuth } from '../lib/auth';
import { homeFor } from '../lib/permissions';

export function Forbidden() {
  const { session } = useAuth();
  return (
    <>
      <h1>Không có quyền truy cập</h1>
      <section className="card">
        <p>Vai trò hiện tại không được phép xem trang này.</p>
        {session && <Link to={homeFor(session.role)}>Về trang chính của vai trò</Link>}
      </section>
    </>
  );
}

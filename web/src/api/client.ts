// Client gọi FastAPI. Mọi type lấy từ schema.d.ts (sinh bằng `npm run gen:api`), không gõ tay.
import type { components, paths } from './schema';

const BASE = import.meta.env.VITE_API_BASE_URL ?? '/api';

type Schemas = components['schemas'];
export type Source = Schemas['Source'];
export type Batch = Schemas['Batch'];
export type QualityCheck = Schemas['QualityCheck'];
export type QualityRun = Schemas['QualityRun'];
export type LayerTable = Schemas['LayerTable'];
export type CatalogTable = Schemas['Table'];
export type CatalogColumn = Schemas['Column'];
export type ResponseMeta = Schemas['Meta'];

export type GetPath = {
  [P in keyof paths]: paths[P] extends { get: unknown } ? P : never;
}[keyof paths];

export type ApiResponse<P extends GetPath> = paths[P]['get'] extends {
  responses: { 200: { content: { 'application/json': infer R } } };
}
  ? R
  : never;

type QueryOf<P extends GetPath> = paths[P]['get'] extends { parameters: { query?: infer Q } }
  ? Q
  : never;

type PathOf<P extends GetPath> = paths[P]['get'] extends { parameters: { path: infer A } }
  ? A
  : never;

export interface Request<P extends GetPath> {
  query?: QueryOf<P>;
  path?: PathOf<P>;
}

export function buildUrl<P extends GetPath>(path: P, req: Request<P> = {}): string {
  let url = path as string;
  for (const [k, v] of Object.entries((req.path ?? {}) as Record<string, string>)) {
    url = url.replace(`{${k}}`, encodeURIComponent(v));
  }
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries((req.query ?? {}) as Record<string, unknown>)) {
    if (v !== undefined && v !== null && v !== '') qs.set(k, String(v));
  }
  const q = qs.toString();
  return `${BASE}${url}${q ? `?${q}` : ''}`;
}

/** Lỗi HTTP có mã trạng thái, để nơi gọi phân biệt 401/403/503 mà không đoán từ chuỗi. */
export class ApiError extends Error {
  readonly status: number;
  constructor(status: number, message: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

// auth.tsx đăng ký cầu nối này; client không import auth để tránh vòng phụ thuộc.
interface AuthBridge {
  getToken: () => string | undefined;
  onUnauthorized: () => void;
}
let bridge: AuthBridge = { getToken: () => undefined, onUnauthorized: () => undefined };
export function setAuthBridge(b: AuthBridge): void {
  bridge = b;
}

// Phiên bản dữ liệu bác sĩ đã chọn (lib/datasetRelease.ts). API đọc bản chụp của phiên bản này.
let modelVersions: Record<string, string | undefined> = {};
/** Phiên bản mô hình bác sĩ đang dùng (uc8, clusters); thiếu = bản đang công bố. */
export function setModelVersions(versions: Record<string, string | undefined>): void {
  modelVersions = versions;
}

let datasetVersion: string | undefined;
export function setDatasetVersion(version: string | undefined): void {
  datasetVersion = version;
}

/** Lấy `detail` tiếng Việt từ body lỗi của FastAPI; không có thì dùng mã trạng thái. */
async function errorOf(res: Response): Promise<ApiError> {
  let detail = `${res.status} ${res.statusText}`;
  try {
    const body = (await res.json()) as { detail?: unknown };
    if (typeof body.detail === 'string') detail = body.detail;
  } catch {
    /* body không phải JSON */
  }
  return new ApiError(res.status, detail);
}

/**
 * Gắn Bearer vào mọi request. 401 (trừ chính request đăng nhập) → đăng xuất + về /login.
 * 403 chỉ ném lỗi: card gọi API tự hiện lỗi trong card; trang đầy đủ "Không có quyền" chỉ do RequireRole.
 */
async function send(url: string, init: RequestInit = {}, isLogin = false): Promise<Response> {
  const headers = new Headers(init.headers);
  const token = bridge.getToken();
  if (token) headers.set('Authorization', `Bearer ${token}`);
  if (datasetVersion) headers.set('X-Dataset-Version', datasetVersion);
  if (modelVersions.uc8) headers.set('X-Model-UC8', modelVersions.uc8);
  if (modelVersions.clusters) headers.set('X-Model-Clusters', modelVersions.clusters);
  const res = await fetch(url, { ...init, headers });
  if (!res.ok) {
    if (res.status === 401 && !isLogin) bridge.onUnauthorized();
    throw await errorOf(res);
  }
  return res;
}

export async function apiGet<P extends GetPath>(path: P, req: Request<P> = {}): Promise<ApiResponse<P>> {
  const res = await send(buildUrl(path, req));
  return res.json() as Promise<ApiResponse<P>>;
}

/** Temporary typed bridge for endpoints until `schema.d.ts` is regenerated from the running API. */
export async function apiGetJson<T>(path: string): Promise<T> {
  const res = await send(`${BASE}${path}`);
  return res.json() as Promise<T>;
}

export async function apiPostJson<T>(path: string, body: unknown): Promise<T> {
  const res = await send(`${BASE}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  return res.json() as Promise<T>;
}

export type PostPath = {
  [P in keyof paths]: paths[P] extends { post: unknown } ? P : never;
}[keyof paths];

type PostBody<P extends PostPath> = paths[P]['post'] extends {
  requestBody: { content: { 'application/json': infer B } };
}
  ? B
  : never;

export type PostResponse<P extends PostPath> = paths[P]['post'] extends { responses: infer R }
  ? R extends { 201: { content: { 'application/json': infer J } } }
    ? J
    : R extends { 200: { content: { 'application/json': infer J } } }
      ? J
      : never
  : never;

/** POST JSON. Lỗi trả ApiError mang `detail` tiếng Việt của máy chủ (vd. 503 khi cơ sở dữ liệu chỉ đọc). */
export async function apiPost<P extends PostPath>(path: P, body: PostBody<P>): Promise<PostResponse<P>> {
  const res = await send(`${BASE}${path as string}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  return res.json() as Promise<PostResponse<P>>;
}

export type LoginBody = Schemas['LoginRequest'];
export type LoginResult = Schemas['LoginResult'];
export type Role = LoginResult['role'];

/** POST /auth/login. Type lấy từ schema.d.ts. */
export async function apiLogin(body: LoginBody): Promise<LoginResult> {
  const res = await send(
    `${BASE}/auth/login`,
    { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) },
    true,
  );
  const env = (await res.json()) as { data: LoginResult };
  return env.data;
}

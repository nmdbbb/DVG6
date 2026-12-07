// Phiên bản mô hình bác sĩ đang dùng, giống phiên bản dữ liệu: mặc định bản quản trị viên công bố mới nhất;
// khi có bản mới, bác sĩ chọn cập nhật ngay hoặc dùng tiếp bản đang dùng. Lựa chọn lưu ở trình duyệt.
import { useCallback, useEffect, useState } from 'react';
import { apiGetJson, setModelVersions } from '../api/client';

export type ModelKind = 'uc8' | 'clusters';
export type ModelRelease = { version: string; published_at: string | null; trained_at: string | null; window: { start: string; end: string } | null };
type Payload = { data: Record<ModelKind, { published: string | null; releases: ModelRelease[] }> };

export const MODEL_LABEL: Record<ModelKind, string> = { uc8: 'Kết cục nghiêm trọng', clusters: 'Cụm triệu chứng' };
const KINDS: ModelKind[] = ['uc8', 'clusters'];
const PINNED = (kind: ModelKind) => `qtdl.modelVersion.${kind}`;
const DISMISSED = (kind: ModelKind) => `qtdl.modelVersionDismissed.${kind}`;
const POLL_MS = 60_000;

function read(key: string): string | undefined {
  try {
    return localStorage.getItem(key) ?? undefined;
  } catch {
    return undefined;
  }
}

function write(key: string, value: string | undefined): void {
  try {
    if (value) localStorage.setItem(key, value);
    else localStorage.removeItem(key);
  } catch {
    /* localStorage bị chặn: lựa chọn chỉ sống trong phiên */
  }
}

type Versions = Partial<Record<ModelKind, string>>;
const readAll = (key: (k: ModelKind) => string): Versions =>
  Object.fromEntries(KINDS.map((k) => [k, read(key(k))]).filter(([, v]) => v)) as Versions;

export interface ModelReleases {
  /** Bản đang dùng của từng mô hình. */
  versions: Versions;
  /** Thông tin bản đang dùng (thời điểm công bố, khoảng train). */
  current: (kind: ModelKind) => ModelRelease | undefined;
  /** Mô hình có bản mới chưa bấm "Dùng tiếp". */
  prompts: { kind: ModelKind; release: ModelRelease }[];
  /** Bản đang dùng không còn phục vụ và đã tự chuyển sang bản mới. */
  switched: { kind: ModelKind; from: string; to: string }[];
  epoch: number;
  update: (kind: ModelKind) => void;
  keep: (kind: ModelKind) => void;
  clearSwitched: () => void;
}

export function useModelReleases(enabled: boolean): ModelReleases {
  const [versions, setVersions] = useState<Versions>(() => (enabled ? readAll(PINNED) : {}));
  const [dismissed, setDismissed] = useState<Versions>(() => readAll(DISMISSED));
  const [data, setData] = useState<Payload['data']>();
  const [switched, setSwitched] = useState<{ kind: ModelKind; from: string; to: string }[]>([]);
  const [epoch, setEpoch] = useState(0);

  // Gán trong render để request đầu tiên của trang đã mang phiên bản đã chọn.
  setModelVersions(enabled ? versions : {});

  const pin = useCallback((kind: ModelKind, next: string | undefined, reload: boolean) => {
    write(PINNED(kind), next);
    setVersions((old) => {
      const updated = { ...old, [kind]: next };
      setModelVersions(updated);
      return updated;
    });
    if (reload) setEpoch((n) => n + 1);
  }, []);

  useEffect(() => {
    if (!enabled) return;
    let alive = true;
    const load = () =>
      apiGetJson<Payload>('/model-releases').then((body) => alive && setData(body.data)).catch(() => undefined);
    void load();
    const timer = window.setInterval(() => void load(), POLL_MS);
    return () => {
      alive = false;
      window.clearInterval(timer);
    };
  }, [enabled]);

  useEffect(() => {
    if (!enabled || !data) return;
    for (const kind of KINDS) {
      const latest = data[kind].published ?? undefined;
      const mine = versions[kind];
      if (!latest) continue;
      if (!mine) pin(kind, latest, false);
      else if (!data[kind].releases.some((r) => r.version === mine)) {
        setSwitched((old) => [...old, { kind, from: mine, to: latest }]);
        pin(kind, latest, true);
      }
    }
  }, [enabled, data, versions, pin]);

  const find = (kind: ModelKind, version: string | undefined) => data?.[kind].releases.find((r) => r.version === version);
  const prompts = KINDS.flatMap((kind) => {
    const latest = data?.[kind].published;
    if (!latest || !versions[kind] || latest === versions[kind] || dismissed[kind] === latest) return [];
    const release = find(kind, latest);
    return release ? [{ kind, release }] : [];
  });

  return {
    versions,
    current: (kind) => find(kind, versions[kind]),
    prompts,
    switched,
    epoch,
    update: (kind) => {
      const latest = data?.[kind].published;
      if (latest) pin(kind, latest, true);
    },
    keep: (kind) => {
      const latest = data?.[kind].published;
      if (!latest) return;
      write(DISMISSED(kind), latest);
      setDismissed((old) => ({ ...old, [kind]: latest }));
    },
    clearSwitched: () => setSwitched([]),
  };
}

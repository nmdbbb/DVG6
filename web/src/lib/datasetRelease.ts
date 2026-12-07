// Phiên bản dữ liệu bác sĩ đang dùng. Mặc định là bản mới nhất quản trị viên phát hành; khi có bản mới,
// bác sĩ chọn cập nhật ngay hoặc dùng tiếp bản đang xem. Lựa chọn lưu ở trình duyệt.
import { useCallback, useEffect, useState } from 'react';
import { apiGetJson, setDatasetVersion } from '../api/client';

type Release = { version: string; status: 'published' | 'legacy'; created_at: string; record_count: number };
type Payload = { data: { latest: string | null; releases: Release[] } };

const PINNED = 'qtdl.datasetVersion';
const DISMISSED = 'qtdl.datasetVersionDismissed';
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

export interface DatasetRelease {
  /** Phiên bản đang dùng. */
  version: string | undefined;
  /** Bản mới nhất, chỉ có khi khác bản đang dùng. */
  newer: Release | undefined;
  /** Hiện thông báo có bản mới (chưa bấm "Dùng tiếp" cho bản này). */
  prompt: boolean;
  /** Bản đang dùng không còn phục vụ và đã tự chuyển sang bản mới nhất. */
  switchedFrom: string | undefined;
  /** Đổi mỗi khi phiên bản đổi, để trang tải lại số liệu. */
  epoch: number;
  update: () => void;
  keep: () => void;
  clearSwitched: () => void;
}

export function useDatasetRelease(enabled: boolean): DatasetRelease {
  const [version, setVersion] = useState<string | undefined>(() => (enabled ? read(PINNED) : undefined));
  const [dismissed, setDismissed] = useState<string | undefined>(() => read(DISMISSED));
  const [releases, setReleases] = useState<Release[]>([]);
  const [latest, setLatest] = useState<string | undefined>();
  const [switchedFrom, setSwitchedFrom] = useState<string | undefined>();
  const [epoch, setEpoch] = useState(0);

  // Gán trong render để request đầu tiên của trang đã mang phiên bản đã chọn.
  setDatasetVersion(enabled ? version : undefined);

  const pin = useCallback((next: string | undefined, reload: boolean) => {
    write(PINNED, next);
    setDatasetVersion(next);
    setVersion(next);
    if (reload) setEpoch((n) => n + 1);
  }, []);

  useEffect(() => {
    if (!enabled) return;
    let alive = true;
    const load = () =>
      apiGetJson<Payload>('/dataset-releases')
        .then((body) => {
          if (!alive) return;
          setReleases(body.data.releases);
          setLatest(body.data.latest ?? undefined);
        })
        .catch(() => undefined);
    void load();
    const timer = window.setInterval(() => void load(), POLL_MS);
    return () => {
      alive = false;
      window.clearInterval(timer);
    };
  }, [enabled]);

  useEffect(() => {
    if (!enabled || !latest) return;
    if (!version) {
      pin(latest, false); // lần đầu: API cũng đang trả bản mới nhất, không cần tải lại
    } else if (!releases.some((r) => r.version === version)) {
      setSwitchedFrom(version);
      pin(latest, true);
    }
  }, [enabled, latest, releases, version, pin]);

  const newer = latest && version && latest !== version ? releases.find((r) => r.version === latest) : undefined;

  return {
    version,
    newer,
    prompt: Boolean(newer && dismissed !== newer.version),
    switchedFrom,
    epoch,
    update: () => latest && pin(latest, true),
    keep: () => {
      if (!newer) return;
      write(DISMISSED, newer.version);
      setDismissed(newer.version);
    },
    clearSwitched: () => setSwitchedFrom(undefined),
  };
}

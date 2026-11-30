import { useEffect, useRef, useState } from "react";
import { cx, Spinner } from "./ui";

type Pdfjs = typeof import("pdfjs-dist");
let pdfjs: Promise<Pdfjs> | null = null;
const loadPdfjs = () =>
  (pdfjs ??= import("pdfjs-dist").then((m) => {
    m.GlobalWorkerOptions.workerSrc = "/pdf.worker.min.mjs";
    return m;
  }));

/** Renders every page of a PDF to canvases sized to the container. */
function PdfPages({ url, onReady, onError, className }: { url: string; onReady: (pages: number) => void; onError: () => void; className?: string }) {
  const box = useRef<HTMLDivElement>(null);
  const ready = useRef(onReady);
  const failed = useRef(onError);
  useEffect(() => {
    ready.current = onReady;
    failed.current = onError;
  });

  useEffect(() => {
    let cancelled = false;
    let destroy: (() => void) | undefined;
    (async () => {
      try {
        const lib = await loadPdfjs();
        const task = lib.getDocument({ url, withCredentials: true });
        destroy = () => void task.destroy();
        const doc = await task.promise;
        const el = box.current;
        if (cancelled || !el) return;
        const width = el.clientWidth || 600;
        const ratio = Math.min(window.devicePixelRatio || 1, 2);
        const canvases: HTMLCanvasElement[] = [];
        for (let n = 1; n <= doc.numPages; n++) {
          const page = await doc.getPage(n);
          const base = page.getViewport({ scale: 1 });
          const viewport = page.getViewport({ scale: (width / base.width) * ratio });
          const canvas = document.createElement("canvas");
          canvas.width = viewport.width;
          canvas.height = viewport.height;
          canvas.style.width = "100%";
          canvas.className = "sheet block bg-white";
          canvas.setAttribute("aria-label", `Page ${n} of ${doc.numPages}`);
          canvas.setAttribute("role", "img");
          await page.render({ canvas, viewport }).promise;
          if (cancelled) return;
          canvases.push(canvas);
        }
        el.replaceChildren(...canvases);
        ready.current(doc.numPages);
      } catch {
        if (!cancelled) failed.current();
      }
    })();
    return () => {
      cancelled = true;
      destroy?.();
    };
  }, [url]);

  return <div ref={box} className={cx("grid gap-4", className)} />;
}

/**
 * A live PDF that swaps without flashing: the next version renders underneath while the
 * current one stays, then fades in over it.
 */
export function PdfSheet({ url, className, label }: { url: string | null; className?: string; label?: string }) {
  const [layers, setLayers] = useState<{ url: string; ready: boolean }[]>([]);
  const [failed, setFailed] = useState(false);
  const [shownUrl, setShownUrl] = useState<string | null>(null);
  if (url !== shownUrl) {
    setShownUrl(url);
    setFailed(false);
    if (url) setLayers((l) => [...l.filter((x) => x.ready).slice(-1), { url, ready: false }]);
  }

  const showing = layers.some((l) => l.ready);
  return (
    <div className={cx("relative", className)} aria-label={label} aria-busy={!showing || undefined}>
      {layers.map((l) => (
        <PdfPages
          key={l.url}
          url={l.url}
          className={cx("transition-opacity duration-300", l.ready ? "opacity-100" : "pointer-events-none absolute inset-x-0 top-0 opacity-0")}
          onReady={() => {
            setLayers((ls) => ls.map((x) => (x.url === l.url ? { ...x, ready: true } : x)));
            // After the fade, drop the layers older than this one; keep any newer one still rendering.
            setTimeout(() => setLayers((ls) => ls.slice(Math.max(0, ls.findIndex((x) => x.url === l.url)))), 350);
          }}
          onError={() => setFailed(true)}
        />
      ))}
      {/* Also with no address yet: the editor's first preview is still being made. */}
      {!showing && !failed && (
        <div className="sheet grid aspect-[1/1.294] place-items-center text-ink-3">
          <Spinner />
        </div>
      )}
      {failed && !showing && (
        <div className="sheet grid aspect-[1/1.294] place-items-center px-8 text-center text-[14px] text-ink-3">The preview couldn&rsquo;t be shown.</div>
      )}
    </div>
  );
}

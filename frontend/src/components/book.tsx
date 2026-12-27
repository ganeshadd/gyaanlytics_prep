import type { Cover } from "@/lib/api";

/** Each cover carries a line drawing of its subject. */
const art: Record<Cover, React.ReactNode> = {
  indigo: <><path d="M24 40h92v46H62l-20 18V86H24z" /><path d="M138 70h38v46h-12v16l-18-16h-40V98" /><path d="M42 56h56M42 70h36" /></>,
  marigold: <>{[[100, 40], [54, 64], [146, 64], [38, 110], [100, 92], [162, 110]].map(([x, y]) => <circle key={`${x}${y}`} cx={x} cy={y} r="9" />)}<path d="M92 45 62 59M108 45l30 14M100 49v34M50 72 41 101M150 72l9 29M62 69l30 18M138 69l-30 18M47 108l44-13M153 108l-44-13" /></>,
  bottle: <><path d="M36 40h70M56 60h90M56 80h60M76 100h70M36 120h44" /><path d="M56 52v36M76 92v16" strokeDasharray="3 5" /></>,
  teal: <><rect x="30" y="38" width="62" height="78" /><path d="M30 56h62M30 76h62M30 96h62M60 38v78" /><rect x="118" y="58" width="54" height="66" /><path d="M118 76h54M118 92h54M118 108h54M92 86c14 0 12 14 26 14" /></>,
  brick: <><path d="M32 34v88h140" /><path d="M48 122V92h18v30M78 122V70h18v52M108 122V82h18v40M138 122V48h18v74" /><path d="m48 78 36-22 30 10 40-32" /></>,
  plum: <><circle cx="100" cy="78" r="20" /><path d="M100 58V36M118 88l26 16M82 88l-26 16" /><rect x="86" y="20" width="28" height="16" /><rect x="142" y="98" width="30" height="18" /><rect x="28" y="98" width="30" height="18" /><path d="M146 92a50 50 0 0 0-22-58m4 12-4-12 12-2" /></>,
  slate: <><path d="M30 46h60M54 68h62M84 90h56M116 112h54" strokeWidth="9" /><path d="M30 34v92M76 34v92M124 34v92M170 34v92" strokeDasharray="3 6" /></>,
  rose: <><path d="M30 36h84v50H70L52 102V86H30z" /><path d="M134 62h38v44h-12v14l-16-14h-38V94" /><path d="M64 70v1M60 54c2-9 18-8 16 2-1 6-12 6-12 12" /></>,
};

export function Book({ cover, name, subject, className = "", locked }: { cover: Cover; name: string; subject: string; className?: string; locked?: string }) {
  return (
    <div className={`book book-${cover} text-left ${className}`}>
      <svg viewBox="0 0 200 150" aria-hidden className="absolute inset-x-[10%] top-[5%] w-[84%]" fill="none" stroke="currentColor" strokeWidth="3.5" strokeLinecap="round" strokeLinejoin="round">{art[cover]}</svg>
      <div className="book-label absolute right-[9%] bottom-[8%] left-[13%] flex min-h-[33%] flex-col justify-center px-[5cqw] py-[3cqw]">
        <div className="border-b border-[#17204f55] pb-[1.5cqw] text-[clamp(0.9rem,9.6cqw,1.6rem)] leading-[1.08] font-[650]" style={{ fontStretch: "92%" }}>{name}</div>
        <div className="truncate pt-[2cqw] text-[clamp(0.75rem,7cqw,1.05rem)] leading-tight">{locked ?? subject}</div>
      </div>
    </div>
  );
}

export function Logo({ className = "" }: { className?: string }) {
  return (
    <span className={`inline-flex items-center gap-2.5 ${className}`}>
      <svg viewBox="0 0 32 32" aria-hidden className="size-8 shrink-0"><rect width="32" height="32" rx="4" fill="#2A37A8" /><rect x="7" y="7" width="20" height="18" rx="1.5" fill="#fffdf6" /><path d="M10.5 12.5h13M10.5 16.5h13M10.5 20.5h8" stroke="#2A37A8" strokeWidth="1.6" /><path d="M2.5 1v30" stroke="#17204F" strokeWidth="3" /></svg>
      <span className="text-[1.3rem] leading-none font-bold tracking-tight" style={{ fontStretch: "112%" }}>Gyaanlytics AI</span>
    </span>
  );
}

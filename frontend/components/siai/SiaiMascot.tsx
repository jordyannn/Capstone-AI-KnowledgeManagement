"use client";

export type MascotPose =
  | "idle"
  | "wave"
  | "point-left"
  | "point-right"
  | "nod"
  | "tilt"
  | "think"
  | "happy"
  | "sleep";

type Props = {
  size?: number;
  pose?: MascotPose;
  animated?: boolean;
  flying?: "left" | "right" | null;
  cropHead?: boolean;
  className?: string;
  label?: string;
};

/**
 * Maskot robot SIAI dalam SVG berlapis (buku merah di kepala, layar mata senyum,
 * headphone abu, antena, emblem U + buku di dada) agar tiap bagian dapat bergerak.
 */
export default function SiaiMascot({
  size = 64,
  pose = "idle",
  animated = true,
  flying = null,
  cropHead = false,
  className = "",
  label,
}: Props) {
  const flyClass =
    flying === "left"
      ? "siai-mascot--flying-left"
      : flying === "right"
        ? "siai-mascot--flying-right"
        : "";

  const viewBox = cropHead ? "26 8 188 152" : "0 0 240 280";
  const aspectRatio = cropHead ? 152 / 188 : 280 / 240;

  return (
    <svg
      width={size}
      height={Math.round(size * aspectRatio)}
      viewBox={viewBox}
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      role={label ? "img" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
      className={`siai-mascot siai-mascot--${pose} ${animated ? "siai-animated" : ""} ${flyClass} ${className}`}
    >
      {/* Ground shadow (hidden when cropped to head for logo) */}
      {!cropHead && (
        <ellipse className="siai-shadow" cx="120" cy="264" rx="58" ry="10" fill="#18181B" opacity="0.18" />
      )}

      {/* Legs & torso (hidden when cropped for compact logo) */}
      {!cropHead && (
        <>
          <g className="siai-legs">
            {/* Left leg */}
            <rect x="82" y="218" width="26" height="26" rx="8" fill="#64748B" stroke="#18181B" strokeWidth="4.5" />
            <path d="M68 250 C68 236 80 230 96 230 C110 230 116 238 116 250 C116 256 111 259 104 259 L74 259 C70 259 68 256 68 250 Z" fill="#FFFFFF" stroke="#18181B" strokeWidth="4.5" />
            <path d="M74 253 L110 253" stroke="#94A3B8" strokeWidth="4" strokeLinecap="round" />

            {/* Right leg */}
            <rect x="132" y="218" width="26" height="26" rx="8" fill="#64748B" stroke="#18181B" strokeWidth="4.5" />
            <path d="M124 250 C124 238 130 230 144 230 C160 230 172 236 172 250 C172 256 170 259 166 259 L136 259 C129 259 124 256 124 250 Z" fill="#FFFFFF" stroke="#18181B" strokeWidth="4.5" />
            <path d="M130 253 L166 253" stroke="#94A3B8" strokeWidth="4" strokeLinecap="round" />
          </g>

          {/* Left Arm */}
          <g className="siai-arm-l">
            <circle cx="76" cy="170" r="13" fill="#64748B" stroke="#18181B" strokeWidth="4.5" />
            <path d="M65 178 C54 188 49 202 52 214 L67 219 C71 206 75 196 81 186 Z" fill="#FFFFFF" stroke="#18181B" strokeWidth="4.5" strokeLinejoin="round" />
            <circle cx="59" cy="222" r="12" fill="#E2E8F0" stroke="#18181B" strokeWidth="4.5" />
            <path d="M53 224 C56 229 63 229 66 224" stroke="#18181B" strokeWidth="3.5" strokeLinecap="round" />
          </g>

          {/* Right Arm */}
          <g className="siai-arm-r">
            <circle cx="164" cy="170" r="13" fill="#64748B" stroke="#18181B" strokeWidth="4.5" />
            <path d="M175 178 C186 188 191 202 188 214 L173 219 C169 206 165 196 159 186 Z" fill="#FFFFFF" stroke="#18181B" strokeWidth="4.5" strokeLinejoin="round" />
            <circle cx="181" cy="222" r="12" fill="#E2E8F0" stroke="#18181B" strokeWidth="4.5" />
            <path d="M174 224 C177 229 184 229 187 224" stroke="#18181B" strokeWidth="3.5" strokeLinecap="round" />
          </g>

          {/* Neck */}
          <rect x="104" y="144" width="32" height="16" rx="5" fill="#475569" stroke="#18181B" strokeWidth="4" />

          {/* Body / Torso */}
          <g className="siai-body">
            <path
              d="M74 166 C74 154 94 149 120 149 C146 149 166 154 166 166 C166 196 154 224 120 224 C86 224 74 196 74 166 Z"
              fill="#FFFFFF"
              stroke="#18181B"
              strokeWidth="4.5"
            />
            {/* Subtle side shading panels */}
            <path d="M84 188 C86 202 93 213 105 218" stroke="#CBD5E1" strokeWidth="4" strokeLinecap="round" />
            <path d="M156 188 C154 202 147 213 135 218" stroke="#CBD5E1" strokeWidth="4" strokeLinecap="round" />
          </g>
        </>
      )}

      {/* Head assembly */}
      <g className="siai-head">
        {/* Antennas */}
        <g className="siai-antenna-l">
          <line x1="52" y1="88" x2="43" y2="56" stroke="#18181B" strokeWidth="4.5" strokeLinecap="round" />
          <circle cx="42" cy="52" r="7.5" fill="#94A3B8" stroke="#18181B" strokeWidth="4" />
        </g>
        <g className="siai-antenna-r">
          <line x1="188" y1="88" x2="197" y2="56" stroke="#18181B" strokeWidth="4.5" strokeLinecap="round" />
          <circle cx="198" cy="52" r="7.5" fill="#94A3B8" stroke="#18181B" strokeWidth="4" />
        </g>

        {/* Ears / Headphones */}
        <g className="siai-ears">
          <rect x="38" y="84" width="18" height="44" rx="9" fill="#94A3B8" stroke="#18181B" strokeWidth="4.5" />
          <rect x="184" y="84" width="18" height="44" rx="9" fill="#94A3B8" stroke="#18181B" strokeWidth="4.5" />
        </g>

        {/* Outer head frame */}
        <rect x="52" y="54" width="136" height="94" rx="32" fill="#FFFFFF" stroke="#18181B" strokeWidth="5" />
        {/* Inner dark screen */}
        <rect x="65" y="68" width="110" height="66" rx="22" fill="#1E2025" stroke="#18181B" strokeWidth="3.5" />
        {/* Subtle glass sheen */}
        <path d="M84 76 L156 76" stroke="#3F3F46" strokeWidth="3" strokeLinecap="round" opacity="0.65" />

        {/* Eyes */}
        <g className="siai-eyes">
          {pose === "sleep" ? (
            <>
              <line x1="86" y1="103" x2="108" y2="103" stroke="#FFFFFF" strokeWidth="5" strokeLinecap="round" />
              <line x1="132" y1="103" x2="154" y2="103" stroke="#FFFFFF" strokeWidth="5" strokeLinecap="round" />
            </>
          ) : (
            <>
              <path d="M86 106 C88 92 106 92 108 106" stroke="#FFFFFF" strokeWidth="5.5" strokeLinecap="round" fill="none" />
              <path d="M132 106 C134 92 152 92 154 106" stroke="#FFFFFF" strokeWidth="5.5" strokeLinecap="round" fill="none" />
              {/* Tiny cheek glints */}
              <circle cx="80" cy="116" r="3" fill="#FCA5A5" opacity="0.7" />
              <circle cx="160" cy="116" r="3" fill="#FCA5A5" opacity="0.7" />
            </>
          )}
        </g>

        {/* Open red book crown on top of head */}
        <g className="siai-book">
          <path
            d="M66 22 C84 26 106 30 120 40 C134 30 156 26 174 22 L171 50 C152 52 132 58 120 68 C108 58 88 52 69 50 Z"
            fill="#DC2626"
            stroke="#18181B"
            strokeWidth="4.5"
            strokeLinejoin="round"
          />
          <path d="M120 40 L120 66" stroke="#991B1B" strokeWidth="3.5" strokeLinecap="round" />
          <path d="M77 32 C89 34 103 37 112 43" stroke="#F87171" strokeWidth="3.5" strokeLinecap="round" opacity="0.85" />
        </g>
      </g>
    </svg>
  );
}

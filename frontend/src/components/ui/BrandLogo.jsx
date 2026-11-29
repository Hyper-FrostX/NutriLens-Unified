export default function BrandLogo({ size = 28 }) {
  return (
    <svg
      viewBox="0 0 32 32"
      width={size}
      height={size}
      aria-hidden="true"
      style={{ flex: "none" }}
    >
      <circle
        cx="16"
        cy="16"
        r="13.4"
        fill="none"
        stroke="var(--brand)"
        strokeWidth="2.4"
      />
      <path
        d="M22 9.6c0 6.4-3.9 10.2-8.6 10.2-1.2 0-2.3-.3-2.3-.3s.4-6 4.2-8.2c2.5-1.5 6.7-1.7 6.7-1.7Z"
        fill="var(--brand)"
      />
      <path
        d="M10 23.2c0-4.2 2.2-8 5.6-10"
        fill="none"
        stroke="var(--bg)"
        strokeWidth="2.1"
        strokeLinecap="round"
      />
    </svg>
  );
}

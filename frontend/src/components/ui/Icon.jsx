const iconPaths = {
  send: <path d="m3 4 18 8-18 8 4-8Zm4 8h14" />,
  flame: <path d="M12 21c4 0 6-2.5 6-6 0-3-1.5-4.5-3-6-.3 2-1.3 2.8-2 3-2-2-2-5-1-8-4 3-6 6.5-6 11 0 3.5 2 6 6 6Z" />,
  protein: <path d="m4 9 5 5m1-4 4 4m0-9 5 5M3 11l5-5m8 12 5-5M8 16l8-8" />,
  carbs: <path d="M12 21V4m0 6C7 10 5 8 5 5c4 0 7 2 7 5Zm0 5c5 0 7-2 7-5-4 0-7 2-7 5Zm0 4c-5 0-7-2-7-5 4 0 7 2 7 5Z" />,
  fat: <path d="M12 3c2 4 6 7.7 6 11.5a6 6 0 0 1-12 0C6 10.7 10 7 12 3Z" />,
  overview: (
    <>
      <rect x="3.5" y="3.5" width="7" height="7" rx="1.5" />
      <rect x="13.5" y="3.5" width="7" height="7" rx="1.5" />
      <rect x="3.5" y="13.5" width="7" height="7" rx="1.5" />
      <rect x="13.5" y="13.5" width="7" height="7" rx="1.5" />
    </>
  ),
  scan: (
    <>
      <path d="M8 3.75H5.75A2 2 0 0 0 3.75 5.75V8" />
      <path d="M16 3.75h2.25a2 2 0 0 1 2 2V8" />
      <path d="M20.25 16v2.25a2 2 0 0 1-2 2H16" />
      <path d="M8 20.25H5.75a2 2 0 0 1-2-2V16" />
      <path d="M7.5 12h9" />
    </>
  ),
  camera: (
    <>
      <path d="M14.5 4h-5L8 6.5H5A2 2 0 0 0 3 8.5v9a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-9a2 2 0 0 0-2-2h-3L14.5 4Z" />
      <circle cx="12" cy="13" r="3.5" />
    </>
  ),
  upload: (
    <>
      <path d="M12 16V4m0 0L7.5 8.5M12 4l4.5 4.5" />
      <path d="M4 16v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2" />
    </>
  ),
  image: (
    <>
      <rect x="3" y="5" width="18" height="14" rx="1.5" />
      <path d="m3 16 4.5-4.5a2 2 0 0 1 2.8 0L15 16" />
      <path d="m14 12 1.6-1.6a2 2 0 0 1 2.8 0L21 13" />
      <circle cx="8.5" cy="9" r="1" />
    </>
  ),
  ingredients: (
    <>
      <circle cx="5" cy="6" r="1" />
      <path d="M9 6h10" />
      <circle cx="5" cy="12" r="1" />
      <path d="M9 12h10" />
      <circle cx="5" cy="18" r="1" />
      <path d="M9 18h10" />
    </>
  ),
  book: (
    <>
      <path d="M4 5.5A1.5 1.5 0 0 1 5.5 4H10a2 2 0 0 1 2 2v14a2 2 0 0 0-2-2H5.5A1.5 1.5 0 0 1 4 16.5v-11Z" />
      <path d="M20 5.5A1.5 1.5 0 0 0 18.5 4H14a2 2 0 0 0-2 2v14a2 2 0 0 1 2-2h4.5a1.5 1.5 0 0 0 1.5-1.5v-11Z" />
    </>
  ),
  history: (
    <>
      <path d="M3.5 12a8.5 8.5 0 1 0 2.6-6.1" />
      <path d="M3.5 4.5V10h5.5M12 8v4.4l3 1.8" />
    </>
  ),
  profile: (
    <>
      <circle cx="12" cy="8" r="3.5" />
      <path d="M4.5 20.5a7.5 7.5 0 0 1 15 0" />
    </>
  ),
  settings: (
    <>
      <circle cx="12" cy="12" r="3" />
      <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c.26.6.85 1 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z" />
    </>
  ),
  shield: (
    <>
      <path d="M12 3 4.5 6.5v5.5c0 4.6 3.2 8.7 7.5 9.8 4.3-1.1 7.5-5.2 7.5-9.8V6.5L12 3Z" />
      <path d="m9 12 2 2 4-4" />
    </>
  ),
  sparkle: (
    <>
      <path d="m12 3 1.6 4.4L18 9l-4.4 1.6L12 15l-1.6-4.4L6 9l4.4-1.6L12 3Z" />
      <path d="m18.5 15 .8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8.8-2.2Z" />
    </>
  ),
  check: <path d="M4.5 12.5 9 17l10.5-10.5" />,
  close: (
    <>
      <path d="M6 6l12 12" />
      <path d="M18 6 6 18" />
    </>
  ),
  alert: (
    <>
      <path d="M12 8.5v5m0 3.2v.3" />
      <path d="M10.3 3.9 2.6 17.2A1.7 1.7 0 0 0 4.1 19.8h15.8a1.7 1.7 0 0 0 1.5-2.6L13.7 3.9a1.7 1.7 0 0 0-3 0Z" />
    </>
  ),
  info: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 11v5.5M12 7.8v.2" />
    </>
  ),
  sun: (
    <>
      <circle cx="12" cy="12" r="4.5" />
      <path d="M12 2v2.2M12 19.8V22M4.2 4.2l1.6 1.6M18.2 18.2l1.6 1.6M2 12h2.2M19.8 12H22M4.2 19.8l1.6-1.6M18.2 5.8l1.6-1.6" />
    </>
  ),
  moon: <path d="M20 14.4A8.5 8.5 0 1 1 9.6 4 6.8 6.8 0 0 0 20 14.4Z" />,
  login: (
    <>
      <path d="M9 8V6a2 2 0 0 1 2-2h7a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-7a2 2 0 0 1-2-2v-2" />
      <path d="M14 12H3m0 0 3.5-3.5M3 12l3.5 3.5" />
    </>
  ),
  arrowLeft: <path d="M19 12H5m0 0 6-6M5 12l6 6" />,
  arrowRight: <path d="M5 12h14m-6-6 6 6-6 6" />,
  arrowDown: <path d="M12 5v14m0 0 6-6m-6 6-6-6" />,
  expand: <path d="M8 3H3v5m0-5 6 6m7-6h5v5m0-5-6 6M3 16v5h5m-5 0 6-6m10 6v-5m0 5h-5m5 0-6-6" />,
  collapse: <path d="M9 3v6H3m0 0 7-7m5 19v-6h6m0 0-7 7M3 15h6v6m0 0-7-7m19-5h-6V3m0 0 7 7" />,
  package: <path d="m3.5 7.5 8.5-4 8.5 4v9L12 21l-8.5-4.5zm0 0L12 12l8.5-4.5M12 12v9m-4.25-15.5 8.5 4.25" />,
  edit: <path d="m14.5 5.5 4 4M4 20l4.5-1 11-11a2.8 2.8 0 0 0-4-4l-11 11z" />,
  more: <><circle cx="5" cy="12" r="1" /><circle cx="12" cy="12" r="1" /><circle cx="19" cy="12" r="1" /></>,
  message: <path d="M20 15a3 3 0 0 1-3 3h-6l-5 3v-3a3 3 0 0 1-3-3V7a3 3 0 0 1 3-3h11a3 3 0 0 1 3 3zm-12-4h7" />,
  refresh: (
    <>
      <path d="M20 11a8 8 0 1 0-2.5 6" />
      <path d="M20 5.5V11h-5.5" />
    </>
  ),
  search: (
    <>
      <circle cx="11" cy="11" r="7" />
      <path d="m20 20-3.5-3.5" />
    </>
  ),
};

export default function Icon({ name, size = 20, className = "" }) {
  return (
    <svg
      aria-hidden="true"
      className={className}
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      {iconPaths[name] ?? iconPaths.sparkle}
    </svg>
  );
}

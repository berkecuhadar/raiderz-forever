import React from 'react';

interface LogoProps {
  size?: number;
}

/** Same mark as public/favicon.svg, inlined so it follows the page without extra requests. */
export const Logo: React.FC<LogoProps> = ({ size = 28 }) => (
  <svg width={size} height={size} viewBox="0 0 64 64" role="img" aria-label="Raiderz Forever" className="logo">
    <rect width="64" height="64" rx="14" className="logo-bg" />
    <path
      d="M22 47V17h12.5a10 10 0 0 1 0 20H22M34 37l10 10"
      fill="none"
      className="logo-mark"
      strokeWidth="6"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  </svg>
);

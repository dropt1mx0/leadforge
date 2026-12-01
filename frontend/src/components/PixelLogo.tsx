import React from "react";

export function PixelLogo({ size = 28 }: { size?: number }) {
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 16 16"
      width={size}
      height={size}
      shapeRendering="crispEdges"
      aria-label="ParsLead Pixel Logo"
      className="shrink-0"
    >
      {/* Chamfered Dark Graphite Pixel Tile */}
      <rect x="1" y="0" width="14" height="16" fill="#242B38" />
      <rect x="0" y="1" width="16" height="14" fill="#242B38" />
      <rect x="2" y="1" width="12" height="14" fill="#11141A" />
      <rect x="1" y="2" width="14" height="12" fill="#11141A" />

      {/* Top subtle highlight pixel bar */}
      <rect x="2" y="1" width="12" height="1" fill="#1D232E" />

      {/* Pixel "P" Emblem in Safety Orange */}
      <rect x="4" y="3" width="6" height="1" fill="#FB923C" />
      <rect x="4" y="4" width="2" height="1" fill="#F97316" />
      <rect x="9" y="4" width="2" height="1" fill="#FB923C" />
      <rect x="4" y="5" width="2" height="1" fill="#F97316" />
      <rect x="5" y="5" width="1" height="1" fill="#FDBA74" />
      <rect x="10" y="5" width="2" height="1" fill="#F97316" />
      <rect x="4" y="6" width="2" height="1" fill="#F97316" />
      <rect x="9" y="6" width="2" height="1" fill="#F97316" />
      <rect x="4" y="7" width="6" height="1" fill="#F97316" />
      <rect x="4" y="8" width="2" height="1" fill="#EA580C" />
      <rect x="4" y="9" width="2" height="1" fill="#EA580C" />
      <rect x="4" y="10" width="2" height="1" fill="#C2410C" />
      <rect x="4" y="11" width="2" height="1" fill="#C2410C" />

      {/* Parsed Data Nodes / Verified Signal Pixels */}
      <rect x="9" y="10" width="1" height="1" fill="#38BDF8" />
      <rect x="11" y="9" width="1" height="1" fill="#10B981" />
      <rect x="11" y="11" width="2" height="1" fill="#10B981" />
      <rect x="12" y="10" width="1" height="1" fill="#34D399" />
    </svg>
  );
}

/* Paradise Restaurant Tlemcen — shared brand art (crest, wordmark, rosette).
   The static, non-animated twin of the crest is static/crest.svg, built by
   tools/build_brand_assets.py from the same geometry: keep them in sync. */
(function (global) {
  "use strict";

  const ARCH_OUTER = "M42 228V140A66 66 0 1 1 158 140V228Z";
  const P_PATH = "M66 64H114C142 64 158 80 158 102C158 124 142 140 114 140H98V166C98 170 101 172 106 172H112V178H66V172H72C77 172 80 170 80 166V76C80 72 77 70 72 70H66Z M98 76V128H112C130 128 139 118 139 102C139 86 130 76 112 76Z";

  const LAUREL = (() => {
    const P0 = [98, 212], C = [70, 214], P1 = [60, 186];
    const leaves = [];
    for (let i = 0; i < 6; i++) {
      const u = 0.16 + i * 0.155;
      const x = (1 - u) ** 2 * P0[0] + 2 * (1 - u) * u * C[0] + u * u * P1[0];
      const y = (1 - u) ** 2 * P0[1] + 2 * (1 - u) * u * C[1] + u * u * P1[1];
      const dx = 2 * (1 - u) * (C[0] - P0[0]) + 2 * u * (P1[0] - C[0]);
      const dy = 2 * (1 - u) * (C[1] - P0[1]) + 2 * u * (P1[1] - C[1]);
      const len = Math.hypot(dx, dy) || 1;
      const side = i % 2 ? 1 : -1;
      const cx = x + (-dy / len) * side * 3.2;
      const cy = y + (dx / len) * side * 3.2;
      const ang = Math.atan2(dy, dx) * 180 / Math.PI + side * 34;
      leaves.push(`<ellipse cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" rx="5.4" ry="2.1" transform="rotate(${ang.toFixed(1)} ${cx.toFixed(1)} ${cy.toFixed(1)})"/>`);
    }
    return { stem: `M${P0[0]} ${P0[1]}Q${C[0]} ${C[1]} ${P1[0]} ${P1[1]}`, leaves: leaves.join("") };
  })();

  /* Elements carry .cr-line (stroke draw) / .cr-fill (fade) / .cr-pop classes with a
     --d delay so a page can animate the reveal with CSS; static copies ignore them. */
  function crestSVG(uid, opts) {
    const brushed = !opts || opts.brushed !== false;
    const id = s => `${s}-${uid}`;
    const filter = brushed ? `filter="url(#${id("brush")})"` : "";
    const mirror = `transform="translate(200 0) scale(-1 1)"`;
    return `<svg xmlns="http://www.w3.org/2000/svg" class="crest-svg" viewBox="0 0 200 240" role="img" aria-label="Paradise Restaurant Tlemcen">
      <defs>
        <linearGradient id="${id("gold")}" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stop-color="#f6e7bb"/><stop offset=".22" stop-color="#d4b06a"/><stop offset=".46" stop-color="#9c7a38"/>
          <stop offset=".64" stop-color="#ead08f"/><stop offset=".82" stop-color="#b8924a"/><stop offset="1" stop-color="#f3dfa6"/>
        </linearGradient>
        <radialGradient id="${id("em")}" cx=".5" cy=".38" r=".72">
          <stop offset="0" stop-color="#2c4d42"/><stop offset=".55" stop-color="#182420"/><stop offset="1" stop-color="#0e1513"/>
        </radialGradient>
        <linearGradient id="${id("shine")}" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" stop-color="#fff8e6" stop-opacity="0"/><stop offset=".5" stop-color="#fff8e6" stop-opacity=".5"/><stop offset="1" stop-color="#fff8e6" stop-opacity="0"/>
        </linearGradient>
        <clipPath id="${id("clip")}"><path d="${ARCH_OUTER}"/></clipPath>
        ${brushed ? `<filter id="${id("brush")}" x="-5%" y="-5%" width="110%" height="110%">
          <feTurbulence type="fractalNoise" baseFrequency="0.012 0.85" numOctaves="2" seed="7" result="n"/>
          <feColorMatrix in="n" type="saturate" values="0" result="g"/>
          <feBlend in="SourceGraphic" in2="g" mode="soft-light" result="b"/>
          <feComposite in="b" in2="SourceGraphic" operator="in"/>
        </filter>` : ""}
      </defs>
      <path class="cr-fill" style="--d:.45s" d="${ARCH_OUTER}" fill="url(#${id("em")})"/>
      <g fill="none" stroke="url(#${id("gold")})" stroke-linecap="round" ${filter}>
        <path class="cr-line" style="--d:0s" pathLength="1" d="${ARCH_OUTER}" stroke-width="3.2"/>
        <path class="cr-fill" style="--d:.55s" d="M48 220V141A60.5 60.5 0 1 1 152 141V220" stroke-width="1.6" stroke-dasharray="0 5.2"/>
        <path class="cr-line" style="--d:.12s" pathLength="1" d="M54 220V142A55 55 0 1 1 146 142V220" stroke-width="1.2" stroke-opacity=".8"/>
        <path class="cr-line" style="--d:.25s" pathLength="1" d="M28 229H172" stroke-width="2.6"/>
        <path class="cr-line" style="--d:.32s" pathLength="1" d="M38 235H162" stroke-width="1"/>
        <path class="cr-line" style="--d:.4s" pathLength="1" d="${LAUREL.stem}" stroke-width="1.3"/>
        <path class="cr-line" style="--d:.4s" pathLength="1" d="${LAUREL.stem}" stroke-width="1.3" ${mirror}/>
      </g>
      <g fill="url(#${id("gold")})" ${filter}>
        <g class="cr-fill" style="--d:.7s">${LAUREL.leaves}<g ${mirror}>${LAUREL.leaves}</g></g>
        <g class="cr-fill cr-pop" style="--d:.6s">
          <path d="M93 17H107V31H93Z"/><path d="M100 14.1L109.9 24L100 33.9L90.1 24Z"/>
          <circle cx="100" cy="24" r="2.6" fill="#0e1513"/>
        </g>
        <circle class="cr-fill" style="--d:.75s" cx="78" cy="31" r="1.8"/>
        <circle class="cr-fill" style="--d:.75s" cx="122" cy="31" r="1.8"/>
      </g>
      <g transform="translate(100 124) scale(.66) translate(-112 -121)">
        <path class="cr-fill" style="--d:.6s" d="${P_PATH}" fill-rule="evenodd" fill="#050908" opacity=".75" transform="translate(0 2.6)"/>
        <path class="cr-fill" style="--d:.6s" d="${P_PATH}" fill-rule="evenodd" fill="url(#${id("gold")})" ${filter}/>
        <path class="cr-line" style="--d:.15s" pathLength="1" d="${P_PATH}" fill="none" stroke="#f6e7bb" stroke-width="1.5" stroke-opacity=".55"/>
      </g>
      <g clip-path="url(#${id("clip")})"><g transform="skewX(-16)">
        <rect class="cr-shine" x="-110" y="-20" width="56" height="280" fill="url(#${id("shine")})"/>
      </g></g>
    </svg>`;
  }

  function wordmarkSVG(uid) {
    const g = `wm-${uid}`;
    return `<svg class="wordmark" viewBox="0 0 400 108" role="img" aria-label="Paradise Restaurant Tlemcen">
      <defs>
        <linearGradient id="${g}" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stop-color="#f8ebc4"/><stop offset=".45" stop-color="#d4b06a"/>
          <stop offset=".56" stop-color="#a8833f"/><stop offset="1" stop-color="#ecd59b"/>
        </linearGradient>
      </defs>
      <text x="200" y="54" text-anchor="middle" font-family="Cinzel, Georgia, serif" font-weight="700" font-size="50"
            textLength="372" lengthAdjust="spacing" fill="url(#${g})">PARADISE</text>
      <g stroke="url(#${g})" stroke-width="1"><line x1="34" y1="72" x2="182" y2="72"/><line x1="218" y1="72" x2="366" y2="72"/></g>
      <path d="M200 66L206 72L200 78L194 72Z" fill="url(#${g})"/>
      <text x="200" y="100" text-anchor="middle" font-family="Cinzel, Georgia, serif" font-weight="600" font-size="14"
            textLength="292" lengthAdjust="spacing" fill="#e9dcc0">RESTAURANT · TLEMCEN</text>
    </svg>`;
  }

  function rosetteSVG() {
    let s = "";
    [40, 68, 98, 130, 162, 196].forEach(r => {
      const b = r * Math.SQRT1_2;
      s += `<path d="M200 ${200 - r}L${200 + r} 200L200 ${200 + r}L${200 - r} 200Z"/>`;
      s += `<rect x="${(200 - b).toFixed(1)}" y="${(200 - b).toFixed(1)}" width="${(2 * b).toFixed(1)}" height="${(2 * b).toFixed(1)}"/>`;
    });
    return `<svg viewBox="0 0 400 400" width="100%" height="100%" fill="none" stroke="currentColor" stroke-width="1.2">${s}<circle cx="200" cy="200" r="22"/></svg>`;
  }

  /* Fill every [data-crest] / [data-wordmark] placeholder in the page. */
  function mount(root) {
    (root || document).querySelectorAll("[data-crest]").forEach(el => {
      el.innerHTML = crestSVG(el.dataset.crest, { brushed: el.dataset.crest !== "hdr" });
    });
    (root || document).querySelectorAll("[data-wordmark]").forEach(el => {
      el.innerHTML = wordmarkSVG(el.dataset.wordmark);
    });
  }

  global.ParadiseBrand = { crestSVG, wordmarkSVG, rosetteSVG, mount };
})(window);

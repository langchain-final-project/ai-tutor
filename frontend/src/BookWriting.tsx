export function BookWriting() {
  return <div className="book-writing" aria-hidden="true">
    <svg className="book-writing-book" viewBox="0 0 320 200" fill="none">
    <rect x="54" y="45" width="212" height="134" rx="8" fill="#DDE1F3" stroke="#263C60" strokeWidth="2.4" />
    <path d="M72 36h76q12 0 12 13v127q-4-6-12-6H72q-9 0-9-9V45q0-9 9-9Z" fill="#FFFFFF" stroke="#263C60" strokeWidth="2.4" strokeLinejoin="round" />
    <path d="M160 49q0-13 13-13h75q9 0 9 9v116q0 9-9 9h-75q-9 0-13 6Z" fill="#FFFFFF" stroke="#263C60" strokeWidth="2.4" strokeLinejoin="round" />
    <path d="M80 66q10-11 13-3t10 0q4-3 10 1m8-1q11 3 22 0M81 83q9-6 12 0t10-1q5 6 11 1t13 0q6-2 15-1M81 117q9-8 14-2t12 1q5-4 11-1t25 0M81 135q9-3 17 0t21 0M178 65q8-7 12-1t13 0q5-4 13 1t22-1M179 83q9-5 14 0t13-1q7 5 13 0t20 0M179 117q9-4 15 0t14-1q7 3 14 0" fill="none" stroke="#8997AE" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
    <path d="M28 47V30q0-10 10-10h18M264 20h18q10 0 10 10v17M28 166v14q0 10 10 10h18M264 190h18q10 0 10-10v-14" fill="none" stroke="#263C60" strokeWidth="2.4" strokeLinecap="round" />

      <path className="book-writing-handwriting" d="M180 146C185 140 188 139 190 145C191 149 194 149 197 145C200 141 202 143 204 146C207 149 209 143 212 145C215 148 219 142 222 145C225 147 229 143 232 145L235 144" pathLength="1" fill="none" stroke="#496581" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round"/>
    </svg>
    <svg className="book-writing-pencil" viewBox="0 0 88 88" fill="none">
    <path d="m60 14 5-5q4-4 8 0l6 6q4 4 0 8l-5 5Z" fill="#FFE879" stroke="#263C60" strokeWidth="2.3" strokeLinejoin="round" />
    <path d="m16 58 44-44 14 14-44 44Z" fill="#FEE160" stroke="#263C60" strokeWidth="2.3" strokeLinejoin="round" />
    <path d="m23 65 44-44 6 6-44 44Z" fill="#F3CB45" />
    <path d="m16 58 14 14-22 8Z" fill="#E2EAF3" stroke="#263C60" strokeWidth="2.3" strokeLinejoin="round" />
    <path d="m8 80 4-11 7 7Z" fill="#263C60" />
    <path d="m58 17 13 13" stroke="#FFFFFF" strokeWidth="2" />
</svg>
    <div className="book-writing-scan-bounds"><svg className="book-writing-scan" viewBox="0 0 264 56" fill="none"><defs><linearGradient id="bookScan" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#65C7DA" stopOpacity=".24" /><stop offset="1" stopColor="#65C7DA" stopOpacity="0" /></linearGradient></defs><rect x="0" y="1" width="264" height="55" fill="url(#bookScan)" /><path d="M1 1h262" stroke="#62C3D8" strokeWidth="2.2" strokeLinecap="round" /></svg></div>
  </div>;
}

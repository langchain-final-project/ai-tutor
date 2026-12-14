// Used by native list summaries, accessibility labels and the safe KaTeX fallback.
// No changes to the OCR source, editable text or mathematical value.
const symbols: Record<string,string> = {
  times:'×', cdot:'·', cdotp:'·', div:'÷', pm:'±', mp:'∓', mid:'∣', vert:'|', lvert:'|', rvert:'|',
  angle:'∠', measuredangle:'∡', triangle:'△', bigtriangleup:'△', square:'□', Box:'□', blacktriangle:'▲',
  circ:'∘', degree:'°', deg:'deg', bigcirc:'○', odot:'⊙', prime:'′', frown:'⌢', perp:'⊥', bot:'⊥', parallel:'∥',
  cong:'≅', sim:'∼', approx:'≈', equiv:'≡', propto:'∝', simeq:'≃', le:'≤', leq:'≤', ge:'≥', geq:'≥',
  lt:'<', gt:'>', ne:'≠', neq:'≠', in:'∈', notin:'∉', subset:'⊂', subseteq:'⊆', cup:'∪', cap:'∩', emptyset:'∅',
  therefore:'∴', because:'∵', to:'→', rightarrow:'→', longrightarrow:'→', Rightarrow:'⇒', Longrightarrow:'⇒',
  leftarrow:'←', Leftarrow:'⇐', leftrightarrow:'↔', longleftrightarrow:'↔', iff:'⇔', Leftrightarrow:'⇔', Longleftrightarrow:'⇔',
  pi:'π', theta:'θ', alpha:'α', beta:'β', gamma:'γ', delta:'δ', Delta:'Δ', sigma:'σ', ell:'ℓ', lambda:'λ', mu:'μ',
  infty:'∞', ldots:'…', dots:'…', cdots:'⋯', vdots:'⋮', ddots:'⋱', star:'⋆', bigstar:'★', bullet:'•',
  lbrack:'[', rbrack:']', lbrace:'{', rbrace:'}', langle:'⟨', rangle:'⟩', lfloor:'⌊', rfloor:'⌋',
  quad:' ', qquad:' ', enspace:' ', thinspace:' ', medspace:' ', thickspace:' ',
  sqrt:'√', sum:'∑', prod:'∏', int:'∫', log:'log', ln:'ln', sin:'sin', cos:'cos', tan:'tan', gcd:'gcd', nabla:'∇',
};
const grouped = new Set(['frac','tfrac','dfrac','overline','underline','widehat','overparen','overrightarrow',
  'overleftarrow','overleftrightarrow','vec','hat','dot','overset','stackrel','xrightarrow','left','right',
  'text','mathrm','mathbf','mathbb','operatorname','boxed']);

// Recover an extra escape layer in stored steps. Leave TeX row separators
// in tables, cases and aligned expressions intact.
export function displayCommands(source: string): string {
  let text = source.replace(/\u000crac/g,'\\frac');
  if (text.includes('\\\\') && !/\\begin\s*\{/.test(text)) {
    text = text.replace(/(^|[^\\])\\\\([A-Za-z]+|[()[\]%])/g, (raw, prefix:string, name:string) =>
      Object.hasOwn(symbols,name) || grouped.has(name) || /^[()[\]%]$/.test(name) ? prefix+'\\'+name : raw);
  }
  // Keep the degree mark with its base, even when the base precedes the
  // first command in Korean prose. Preserve the composition operator f\circ g.
  return text.replace(/\\(angle|measuredangle|triangle|square|parallel|perp|Rightarrow)(?=[A-Z])/g, '\\$1 ')
    .replace(/\^[ \t]*(?:\{[ \t]*(?:\\(?:circ|degree)|°)[ \t]*\}|\\(?:circ|degree)(?![A-Za-z])|°)/g,'°')
    .replace(/(\d)[ \t]*\\(?:degree|circ|deg)(?![A-Za-z])/g,'$1°');
}

export function plainMathText(source: string): string {
  let text = displayCommands(source)
    .replace(/\\\\/g, '\n')
    .replace(/\\(?:begin|end)\s*\{[^{}]*\}(?:\{[|lcrp0-9.\s]*\})?/g, ' ')
    .replace(/\\(?:hline|toprule|midrule|bottomrule|left|right|displaystyle|textstyle)\b/g, '')
    .replace(/\\not\s*\\in\b/g, '∉').replace(/\\not\s*=/g, '≠')
    .replace(/\\not\s*>/g, '≯').replace(/\\not\s*</g, '≮')
    .replace(/\\([A-Za-z]+)/g, (raw,command:string) => Object.hasOwn(symbols,command) ? symbols[command] : raw)
    .replace(/\\mathbb\s*(?:\{([NZQRC])\}|([NZQRC]))/g, (_,a,b) =>
      ({N:'ℕ',Z:'ℤ',Q:'ℚ',R:'ℝ',C:'ℂ'} as Record<string,string>)[a ?? b])
    .replace(/\\(?:text|mathrm|mathbf|mathbb|operatorname|boxed)\s*\{([^{}]*)\}/g, '$1')
    .replace(/\^\{([^{}]+)\}/g, (_,exponent:string) =>
      exponent.length===1 || /^\d+$/.test(exponent) ? '^'+exponent : '^('+exponent+')')
    .replace(/\\(?:overset|stackrel)\s*\{⌢\}\s*\{([^{}]+)\}/g, '⌢$1')
    .replace(/\\(?:widehat|overparen)\s*\{([^{}]*)\}/g, '⌢$1')
    .replace(/\\overleftrightarrow\s*\{([^{}]*)\}/g, '↔$1')
    .replace(/\\(?:vec|overrightarrow)\s*\{([^{}]*)\}/g, '→$1')
    .replace(/\\overleftarrow\s*\{([^{}]*)\}/g, '←$1')
    .replace(/\\xrightarrow\s*\{([^{}]*)\}/g, '→($1)')
    .replace(/\\(overline|dot)(?![a-zA-Z])\s*([a-zA-Z0-9])/g,'\\$1{$2}')
    .replace(/\\(?:dot|hat|overline|underline)\s*\{([^{}]*)\}/g,(raw:string,value:string)=>{
      const mark = raw.startsWith('\\dot') ? '\u0307' : raw.startsWith('\\hat') ? '\u0302'
        : raw.startsWith('\\overline') ? '\u0305' : '\u0332';
      return [...value].map(char=>char+mark).join('');
    });
  if (/\\begin\{(?:align|cases|gather)/.test(source)) text = text.replace(/&/g,' ');
  for (let depth = 0; depth < 12; depth++) {
    // TeX accepts both \frac{1}{2} and single-token arguments such as \frac12.
    const next = text.replace(/\\[dt]?frac(?![a-zA-Z])\s*(?:\{([^{}]*)\}|([a-zA-Z0-9α-ωΑ-Ω]))\s*(?:\{([^{}]*)\}|([a-zA-Z0-9α-ωΑ-Ω]))/g,
      (_,a,b,c,d) => '('+(a ?? b)+')/('+(c ?? d)+')')
      .replace(/√\s*\{([^{}]*)\}/g, '√($1)')
      .replace(/\\(?:text|mathrm|mathbf|mathbb|operatorname|boxed)\s*\{([^{}]*)\}/g, '$1');
    if (next === text) break;
    text = next;
  }
  return text.replace(/\\[A-Za-z]+/g, '?')
    .replace(/\\[()[\]!]/g, '').replace(/\\[,;: ]/g,' ')
    .replace(/\^(?:\{2\}|2(?!\d))/g, '²').replace(/\^(?:\{3\}|3(?!\d))/g, '³')
    .replace(/\^\{([^{}]{2,})\}/g,'^($1)')
    .replace(/\\([%&#_{}$])|[{}$]/g,'$1').replace(/[ \t]+/g, ' ').trim();
}

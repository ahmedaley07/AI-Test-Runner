const base = { width: 18, height: 18, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor',
  strokeWidth: 1.8, strokeLinecap: 'round', strokeLinejoin: 'round' }

const make = (paths) => function Icon({ size = 18, ...p }) {
  return <svg {...base} width={size} height={size} {...p}>{paths}</svg>
}

export const Check = make(<path d="M5 12.5l4.5 4.5L19 7.5" />)
export const Globe = make(<><circle cx="12" cy="12" r="9" /><path d="M3 12h18M12 3c2.5 2.6 3.8 5.6 3.8 9s-1.3 6.4-3.8 9c-2.5-2.6-3.8-5.6-3.8-9S9.5 5.6 12 3z" /></>)
export const Doc = make(<><rect x="5" y="3" width="14" height="18" rx="2.5" /><path d="M9 8h6M9 12h6M9 16h4" /></>)
export const Play = make(<path d="M7 5l12 7-12 7z" />)
export const PlayFill = ({ size = 14 }) => <svg width={size} height={size} viewBox="0 0 24 24"><path d="M7 4.5l13 7.5-13 7.5z" fill="currentColor" /></svg>
export const Chart = make(<path d="M4 20h16M7 16v-5M11 16V6M15 16v-8M19 16v-3" />)
export const Clock = make(<><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></>)
export const Plus = make(<path d="M12 5v14M5 12h14" />)
export const Search = make(<><circle cx="11" cy="11" r="6.5" /><path d="M20 20l-4-4" /></>)
export const Upload = make(<path d="M12 16V4M7 9l5-5 5 5M5 20h14" />)
export const Download = make(<path d="M12 4v12M7 11l5 5 5-5M5 20h14" />)
export const Shield = make(<path d="M12 3l7 3v6c0 4.4-3 8-7 9-4-1-7-4.6-7-9V6z" />)
export const Bolt = make(<path d="M13 3L5 14h6l-1 7 8-11h-6z" />)
export const Monitor = make(<><rect x="3" y="4.5" width="18" height="12" rx="2" /><path d="M9 20h6M12 16.5V20" /></>)
export const Layers = make(<path d="M12 3l9 5-9 5-9-5zM3 13l9 5 9-5" />)
export const Repeat = make(<path d="M17 2l4 4-4 4M3 11V9a3 3 0 013-3h15M7 22l-4-4 4-4M21 13v2a3 3 0 01-3 3H3" />)
export const Bag = make(<><path d="M5 8h14l-1.2 11.2a2 2 0 01-2 1.8H8.2a2 2 0 01-2-1.8z" /><path d="M9 8V6.5a3 3 0 016 0V8" /></>)
export const Building = make(<path d="M4 20V9l8-5 8 5v11M9 20v-6h6v6" />)
export const Bookmark = make(<path d="M7 3h10v18l-5-4-5 4z" />)
export const ChevronLeft = make(<path d="M15 5l-7 7 7 7" />)
export const ChevronRight = make(<path d="M9 5l7 7-7 7" />)
export const Trash = make(<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3" />)
export const X = make(<path d="M6 6l12 12M18 6L6 18" />)
export const Sparkle = ({ size = 14 }) => <svg width={size} height={size} viewBox="0 0 24 24"><path d="M12 2l2.2 7.8L22 12l-7.8 2.2L12 22l-2.2-7.8L2 12l7.8-2.2z" fill="currentColor" /></svg>
export const Swap = make(<path d="M7 4v16M3 8l4-4 4 4M17 20V4M13 16l4 4 4-4" />)
export const More = make(<><circle cx="5" cy="12" r="1.3" /><circle cx="12" cy="12" r="1.3" /><circle cx="19" cy="12" r="1.3" /></>)
export const Logout = make(<path d="M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10" />)
export const Pass = ({ size = 20 }) => <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="var(--green)" strokeWidth="2"><circle cx="12" cy="12" r="9" /><path d="M8 12.5l2.8 2.8L16.5 9.5" strokeLinecap="round" strokeLinejoin="round" /></svg>
export const Fail = ({ size = 20 }) => <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="var(--red)" strokeWidth="2"><circle cx="12" cy="12" r="9" /><path d="M9 9l6 6M15 9l-6 6" strokeLinecap="round" /></svg>
export const Warn = ({ size = 20 }) => <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="var(--orange)" strokeWidth="2"><circle cx="12" cy="12" r="9" /><path d="M12 7.5v5.5M12 16.5v.2" strokeLinecap="round" /></svg>
export const Spinner = ({ size = 20 }) => <svg className="spin" width={size} height={size} viewBox="0 0 24 24" fill="none" strokeWidth="2.2"><circle cx="12" cy="12" r="9" stroke="#cfe3fb" /><path d="M12 3a9 9 0 019 9" stroke="var(--blue)" strokeLinecap="round" /></svg>

export const PROJECT_ICONS = { globe: Globe, bag: Bag, building: Building, bookmark: Bookmark }
export const TYPE_ICONS = { Functional: Check, UI: Monitor, Security: Shield, Performance: Bolt, Compatibility: Layers, Regression: Repeat }

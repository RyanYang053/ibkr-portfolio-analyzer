export const STORAGE_KEY = "portfolio-analyzer";

/** Runs before the first paint so a dark page never flashes white. */
export const THEME_SCRIPT = `(function(){try{var p=JSON.parse(localStorage.getItem("${STORAGE_KEY}")||"{}"),e=document.documentElement;
e.dataset.theme=p.theme==="dark"||(p.theme!=="light"&&matchMedia("(prefers-color-scheme: dark)").matches)?"dark":"light";
if(p.gain)e.dataset.gain=p.gain;if(p.lang)e.lang=p.lang==="zh"?"zh-CN":"en"}catch(_){}})()`;

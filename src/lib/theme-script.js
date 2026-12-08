// Shared by the server layout and the client theme hook, so it must not be a client module.
export const THEME_KEY = "ff.theme";

// Runs in <head> before first paint (with the CSP nonce), so a dark-theme visitor never sees a white flash.
export const THEME_SCRIPT = `(function(){var d=document.documentElement;try{var t=localStorage.getItem(${JSON.stringify(THEME_KEY)});var k=t==="dark"||(t!=="light"&&window.matchMedia("(prefers-color-scheme: dark)").matches);d.dataset.theme=k?"dark":"light"}catch(e){d.dataset.theme="light"}})()`;

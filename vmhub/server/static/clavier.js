// Saisie de texte dans la console d'une VM, indépendante du clavier de l'utilisateur.
//
// Au clavier, noVNC envoie la *position* des touches (événements étendus QEMU) : la VM, en disposition
// américaine (QWERTY), lit donc « q » quand on tape « a » sur un clavier AZERTY, et les chiffres
// demandent Maj. Ici, chaque caractère part sous forme de *keysym* (le caractère lui-même, sans
// position de touche) : QEMU le traduit avec sa table américaine, la même que la VM, et la touche Maj
// est envoyée explicitement quand la disposition américaine la demande. Seul l'ASCII imprimable est
// pris en charge (la VM n'a pas d'accents en disposition américaine).

export const XK_RETURN = 0xff0d;
export const XK_TAB = 0xff09;
export const XK_SHIFT_L = 0xffe1;
const US_SHIFTED = '~!@#$%^&*()_+{}|:"<>?';

/** Liste des frappes [keysym, maj] pour `text` ; lève une erreur sur un caractère non pris en charge. */
export function keystrokes(text, enter = false) {
  const out = [];
  const refused = new Set();
  for (const ch of text.replace(/\r\n?/g, "\n")) {
    const code = ch.codePointAt(0);
    if (ch === "\n") out.push([XK_RETURN, false]);
    else if (ch === "\t") out.push([XK_TAB, false]);
    else if (code >= 0x20 && code <= 0x7e) out.push([code, (ch >= "A" && ch <= "Z") || US_SHIFTED.includes(ch)]);
    else refused.add(ch);
  }
  if (refused.size) {
    throw new Error(`caractère(s) impossible(s) à taper dans la VM (clavier américain) : ${[...refused].join(" ")}`);
  }
  if (enter) out.push([XK_RETURN, false]);
  return out;
}

/** Tape `text` dans la console `rfb` (objet RFB de noVNC connecté). Renvoie le nombre de frappes. */
export function typeText(rfb, text, enter = false) {
  const strokes = keystrokes(text, enter);
  for (const [keysym, shift] of strokes) {
    // code null : noVNC envoie un keysym simple, sans position de touche
    if (shift) rfb.sendKey(XK_SHIFT_L, null, true);
    rfb.sendKey(keysym, null, true);
    rfb.sendKey(keysym, null, false);
    if (shift) rfb.sendKey(XK_SHIFT_L, null, false);
  }
  return strokes.length;
}

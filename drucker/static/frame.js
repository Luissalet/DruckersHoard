// The frame of the app: side panels on a phone, menus that hang from a key, and the light under the pointer.
const shell = document.getElementById('shell');

export function panel(name) {
  if (name) shell.dataset.ve = name;
  else delete shell.dataset.ve;
  for (const key of document.querySelectorAll('[data-panel]')) key.setAttribute('aria-expanded', String(key.dataset.panel === name));
}

for (const key of document.querySelectorAll('[data-panel]')) key.onclick = () => panel(shell.dataset.ve === key.dataset.panel ? null : key.dataset.panel);
const hanging = () => document.querySelectorAll('details.hang[open]');
addEventListener('pointerdown', (event) => { for (const menu of hanging()) if (!menu.contains(event.target)) menu.open = false; });
addEventListener('keydown', (event) => {
  if (event.key !== 'Escape') return;
  const menu = [...hanging()].at(-1);
  if (menu) { menu.open = false; menu.querySelector('summary').focus(); } else if (shell.dataset.ve) panel(null);
});
addEventListener('pointermove', (event) => {
  const key = event.target.closest?.('.h-btn');
  if (key) key.style.setProperty('--x', event.clientX - key.getBoundingClientRect().x + 'px');
}, { passive: true });

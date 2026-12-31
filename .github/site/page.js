const THEME_KEY = 'theme';
const FOLLOW_SYSTEM = 'system';

/** Shares the choice with the Aurora Translations page, which is at the same address. */
function setUpTheme() {
  const root = document.documentElement;
  const label = document.querySelector('#theme');
  const select = label.querySelector('select');
  select.value = root.dataset.theme ?? FOLLOW_SYSTEM;
  label.hidden = false;
  select.addEventListener('change', () => {
    const theme = select.value;
    if (theme === FOLLOW_SYSTEM) {
      delete root.dataset.theme;
    } else {
      root.dataset.theme = theme;
    }
    try {
      if (theme === FOLLOW_SYSTEM) {
        localStorage.removeItem(THEME_KEY);
      } else {
        localStorage.setItem(THEME_KEY, theme);
      }
    } catch (error) {
      // The theme is used all the same, but only until the page is closed.
      console.error('The theme could not be remembered.', error);
    }
  });
}

/** Shows the scripts of the chosen kind that have every word searched for. */
function setUpSearch() {
  const tools = document.querySelector('#tools');
  const search = tools.querySelector('#search');
  const buttons = [...tools.querySelectorAll('[data-kind]')];
  const sections = [...document.querySelectorAll('.kind')];
  const nothing = document.querySelector('#nothing');
  const cards = [...document.querySelectorAll('.card')].map((element) => ({
    element,
    kind: element.closest('.kind').id,
    text: element.dataset.search.toLowerCase(),
  }));
  let chosen = '';

  const show = () => {
    const words = search.value.toLowerCase().split(/\s+/).filter((word) => word !== '');
    const found = cards.filter(({ text }) => words.every((word) => text.includes(word)));
    const isShown = new Set(found.filter(({ kind }) => chosen === '' || kind === chosen));
    for (const card of cards) {
      card.element.hidden = !isShown.has(card);
    }
    for (const section of sections) {
      section.hidden = ![...isShown].some(({ kind }) => kind === section.id);
    }
    for (const button of buttons) {
      const { kind } = button.dataset;
      button.setAttribute('aria-pressed', String(kind === chosen));
      const count = found.filter((card) => kind === '' || card.kind === kind).length;
      button.querySelector('[data-count]').textContent = String(count);
    }
    let message = '';
    if (isShown.size === 0) {
      message = `No script here matches "${search.value.trim()}".`;
    }
    nothing.textContent = message;
  };

  search.addEventListener('input', show);
  for (const button of buttons) {
    button.addEventListener('click', () => {
      chosen = button.dataset.kind;
      show();
    });
  }
  tools.hidden = false;
  // A browser that returns to the page may have kept what was typed.
  show();
}

setUpTheme();
setUpSearch();

import { renderToStaticMarkup } from 'react-dom/server';

import App from './App.jsx';

/** Run 57b5462fc2b749359cd3a0d23eab3fbf, TASK-001, AC-001: the preview shell renders. */
test('renders the preview shell while checking the session', () => {
  for (const path of ['/', '/requests', '/admin/requests']) {
    const markup = renderToStaticMarkup(<App path={path} />);
    expect(markup).toContain('<h1>Leave Portal</h1>');
    expect(markup).toContain('Checking your session…');
  }
});

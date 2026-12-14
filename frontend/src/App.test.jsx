import { renderToStaticMarkup } from 'react-dom/server';

import App from './App.jsx';

/** Run 57b5462fc2b749359cd3a0d23eab3fbf, TASK-001, AC-001: the preview shell renders. */
test('renders the preview shell and reserved request routes', () => {
  expect(renderToStaticMarkup(<App path="/" />)).toContain('<h1>Leave Portal</h1>');
  expect(renderToStaticMarkup(<App path="/requests" />)).toContain('<h1>My leave requests</h1>');
  expect(renderToStaticMarkup(<App path="/admin/requests" />)).toContain(
    '<h1>Review leave requests</h1>',
  );
});

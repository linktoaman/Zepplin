import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

import App from './App.jsx';
import PasswordSetup from './PasswordSetup.jsx';

const { pathname, hash } = window.location;
const isSetup = pathname.replace(/\/+$/, '') === '/password-setup';
const setupToken = isSetup ? new URLSearchParams(hash.slice(1)).get('token') : null;

if (isSetup && hash) {
  window.history.replaceState(null, '', pathname);
}

createRoot(document.getElementById('root')).render(
  <StrictMode>
    {isSetup ? <PasswordSetup token={setupToken} /> : <App path={pathname} />}
  </StrictMode>,
);

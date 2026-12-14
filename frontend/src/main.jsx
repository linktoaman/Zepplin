import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

import '@fontsource/cormorant-garamond/latin-600.css';
import '@fontsource/lora/latin-400.css';
import '@fontsource/lora/latin-600.css';
import App from './App.jsx';
import './styles/portal.css';

const { pathname, hash } = window.location;
const isSetup = pathname.replace(/\/+$/, '') === '/password-setup';
const setupToken = isSetup ? new URLSearchParams(hash.slice(1)).get('token') : null;
const preferredTheme = window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
let initialTheme = preferredTheme;

try {
  const savedTheme = window.localStorage.getItem('zepplin-theme');
  if (savedTheme === 'light' || savedTheme === 'dark') {
    initialTheme = savedTheme;
  }
} catch {
  initialTheme = preferredTheme;
}

if (isSetup && hash) {
  window.history.replaceState(null, '', pathname);
}

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <App path={pathname} setupToken={setupToken} initialTheme={initialTheme} />
  </StrictMode>,
);

import { useCallback, useEffect, useState } from 'react';

import Notice from './components/Notice.jsx';
import PortalShell from './components/PortalShell.jsx';
import EmployeeAccounts from './pages/EmployeeAccounts.jsx';
import PasswordSetup from './pages/PasswordSetup.jsx';
import ApplyForLeave from './pages/requests/ApplyForLeave.jsx';
import MyRequests from './pages/requests/MyRequests.jsx';
import RequestDetail from './pages/requests/RequestDetail.jsx';
import SignIn from './pages/SignIn.jsx';
import apiClient from './services/apiClient.js';

const employeePages = { '/requests': 'My requests', '/requests/new': 'Apply for leave' };
const adminPages = { '/admin/requests': 'Review leave requests', '/admin/accounts': 'Employee accounts' };

function normalize(path) {
  return path.replace(/\/+$/, '') || '/';
}

function landing(account) {
  return account.role === 'admin' ? '/admin/requests' : '/requests';
}

function requestIdFromPath(path) {
  const segment = /^\/requests\/(?!new$)([^/]+)$/.exec(path)?.[1];
  if (!segment) {
    return null;
  }
  try {
    return decodeURIComponent(segment);
  } catch {
    return segment;
  }
}

export default function App({ path = '/', setupToken = null, initialTheme = 'light' }) {
  const isSetupEntry = normalize(path) === '/password-setup';
  const [requestedPath, setRequestedPath] = useState(() => normalize(path));
  const [state, setState] = useState(() => (isSetupEntry
    ? { kind: 'setup', token: setupToken } : { kind: 'checking' }));
  const [checkVersion, setCheckVersion] = useState(0);
  const [theme, setTheme] = useState(initialTheme);
  const [submitted, setSubmitted] = useState(false);
  const onSessionLoss = useCallback(() => {
    setSubmitted(false);
    setRequestedPath('/sign-in');
    setState({
      kind: 'guest', feedback: { tone: 'error', message: 'Your session ended. Please sign in again.' },
    });
  }, []);

  useEffect(() => {
    if (isSetupEntry) {
      return undefined;
    }
    const controller = new AbortController();
    const { signal } = controller;
    apiClient('/auth/session', { signal }).then((session) => {
      if (!signal.aborted) {
        setState({ kind: 'signed-in', session });
      }
    }).catch((error) => {
      if (!signal.aborted) {
        setState({ kind: error.status === 401 ? 'guest' : 'session-error' });
        if (error.status === 401) {
          setRequestedPath('/sign-in');
        }
      }
    });
    return () => controller.abort();
  }, [isSetupEntry, checkVersion]);

  useEffect(() => {
    function onPop() {
      setSubmitted(false);
      setRequestedPath(normalize(window.location.pathname));
    }
    function onPageShow(event) {
      if (event.persisted) {
        window.location.reload();
      }
    }
    window.addEventListener('popstate', onPop);
    window.addEventListener('pageshow', onPageShow);
    return () => {
      window.removeEventListener('popstate', onPop);
      window.removeEventListener('pageshow', onPageShow);
    };
  }, []);

  const account = state.session?.account;
  const pages = account?.role === 'admin' ? adminPages : employeePages;
  const detailId = account?.role === 'employee' ? requestIdFromPath(requestedPath) : null;
  let route = requestedPath;
  if (account && !Object.hasOwn(pages, route) && !detailId) {
    route = landing(account);
  } else if (state.kind === 'guest') {
    route = '/sign-in';
  } else if (state.kind === 'setup') {
    route = '/password-setup';
  }

  useEffect(() => {
    if (route !== requestedPath || route !== window.location.pathname) {
      window.history.replaceState(null, '', route);
    }
  }, [route, requestedPath]);

  useEffect(() => {
    if (state.kind !== 'checking') {
      document.getElementById('portal-main')?.focus();
    }
  }, [route, state.kind]);

  function navigate(destination) {
    if (destination !== route) {
      window.history.pushState(null, '', destination);
      setSubmitted(false);
      setRequestedPath(destination);
    }
  }

  function followRequestLink(event) {
    if (event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) {
      event.preventDefault();
      navigate(event.currentTarget.getAttribute('href'));
    }
  }

  function completeSubmission() {
    navigate('/requests');
    setSubmitted(true);
  }

  function toggleTheme() {
    const nextTheme = theme === 'light' ? 'dark' : 'light';
    setTheme(nextTheme);
    try {
      window.localStorage.setItem('zepplin-theme', nextTheme);
    } catch {
      return;
    }
  }

  function retrySession() {
    setState({ kind: 'checking' });
    setCheckVersion((version) => version + 1);
  }

  async function signOut() {
    const csrfToken = state.session?.csrf_token ?? state.csrfToken;
    setSubmitted(false);
    setState({ kind: 'signing-out' });
    try {
      await apiClient('/auth/sign-out', { method: 'POST', csrfToken });
    } catch (error) {
      if (error.status !== 401) {
        setState({ kind: 'sign-out-error', csrfToken });
        return;
      }
    }
    setState({ kind: 'guest', feedback: { tone: 'success', message: 'You’re signed out.' } });
    setRequestedPath('/sign-in');
  }

  function finishSetup() {
    setRequestedPath('/sign-in');
    setState({
      kind: 'guest', feedback: { tone: 'success', message: 'Password set. Sign in to continue.' },
    });
  }

  let content;
  switch (state.kind) {
    case 'setup':
      content = <PasswordSetup token={state.token} onComplete={finishSetup} />;
      break;
    case 'guest':
      content = <SignIn feedback={state.feedback}
        onSignedIn={(session) => setState({ kind: 'signed-in', session })} />;
      break;
    case 'signed-in': {
      const { csrf_token: csrfToken } = state.session;
      if (route === '/requests') {
        content = <MyRequests submitted={submitted} onFollow={followRequestLink}
          onSessionLoss={onSessionLoss} />;
      } else if (route === '/requests/new') {
        content = <ApplyForLeave csrfToken={csrfToken} onFollow={followRequestLink}
          onSessionLoss={onSessionLoss} onSubmitted={completeSubmission} />;
      } else if (detailId) {
        content = <RequestDetail key={detailId} id={detailId} csrfToken={csrfToken}
          onFollow={followRequestLink} onSessionLoss={onSessionLoss} />;
      } else if (route === '/admin/accounts') {
        content = <EmployeeAccounts csrfToken={csrfToken} onSessionLoss={onSessionLoss} />;
      } else {
        content = (
          <header className="portal-hero portal-page-hero">
            <p className="portal-eyebrow">Leave management</p>
            <h1>{pages[route]}</h1>
            <p>Leave workflows are not yet available.</p>
          </header>
        );
      }
      break;
    }
    default:
      content = (
        <section className="portal-card portal-auth portal-section">
          <h1>Leave Portal</h1>
          {state.kind === 'checking' && <Notice>Checking your session…</Notice>}
          {state.kind === 'signing-out' && <Notice>Signing out…</Notice>}
          {state.kind === 'session-error' && (
            <Notice tone="error">
              Could not check your session. <button type="button" onClick={retrySession}>Try again</button>
            </Notice>
          )}
          {state.kind === 'sign-out-error' && (
            <Notice tone="error">
              Could not confirm sign-out. <button type="button" onClick={signOut}>Retry sign out</button>
            </Notice>
          )}
        </section>
      );
  }

  return (
    <PortalShell account={account} path={route} theme={theme} onTheme={toggleTheme}
      onNavigate={navigate} onSignOut={signOut}>
      {content}
    </PortalShell>
  );
}

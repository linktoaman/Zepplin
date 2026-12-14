const pages = {
  '/requests': 'My leave requests',
  '/admin/requests': 'Review leave requests',
};

export default function App({ path }) {
  const route = path.replace(/\/+$/, '') || '/';
  const title = Object.hasOwn(pages, route) ? pages[route] : 'Leave Portal';

  return (
    <main>
      <header>
        <p>Zepplin</p>
        <h1>{title}</h1>
      </header>
      <p>Leave workflows are not yet available.</p>
    </main>
  );
}

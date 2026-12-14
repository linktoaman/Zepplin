import EmbeddedPostgres from 'embedded-postgres';

const postgres = new EmbeddedPostgres({
  databaseDir: `${process.env.TMPDIR}/cluster`,
  user: 'postgres',
  password: process.env.E2E_PG_PASSWORD,
  port: Number(process.env.E2E_PG_PORT),
  persistent: false,
  initdbFlags: ['--no-sync', '--wal-segsize=1'],
  postgresFlags: ['-c', 'listen_addresses=127.0.0.1', '-c', 'unix_socket_directories=', '-c', 'fsync=off'],
  onLog: (message) => process.stderr.write(message),
});

await postgres.initialise();
await postgres.start();
process.stdout.write('ready\n');

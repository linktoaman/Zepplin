import { execFileSync, spawnSync } from 'node:child_process';
import { chmodSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { basename, resolve } from 'node:path';
import { expect, test as base, type Page } from '@playwright/test';
import {
  confirmDecision, expectQueue, expectReviewStatus, openQueue, openReview, signInAdmin,
} from './administrator-review';
import {
  expectHistoryEntry, expectOriginalDetails, expectRequestCount, openHistory, openWithdrawal,
  requestLink, signInEmployee, withdrawalDialog,
} from './employee-leave';
import { cutoverURL, initialPassword } from './settings';

type Actor = 'admin' | 'riley' | 'casey';
type Employee = Exclude<Actor, 'admin'>;
type Status = 'Pending' | 'Approved' | 'Declined' | 'Withdrawn';
type Account = Parameters<typeof signInAdmin>[1];
type LeaveType = { id: string; label: string; active: boolean };
type CsvRow = Record<string, string>;
type ReportRow = { line: number; outcome: string; field?: string; reason?: string };
type Report = {
  outcome: string; eligible: number; excluded: number; invalid: number; inserted: number; already_imported: number;
};
type CliRequest = { mode: string; batch_id: string; expected_response_id: string };
type CliResponse = {
  exit_code: number; report: Report; row_outcomes: Record<string, string>;
  issues?: Record<string, Partial<ReportRow>>;
};
type Run = {
  rowIds: string[]; expected: CliResponse; exitCode: number | null;
  stdout: { run_id: string; outcome: string }; report: Report & { run_id: string; rows: ReportRow[] };
};
type Checkpoint = {
  history: Record<Employee, string[]>; queue: string[]; status_overrides?: Record<string, Status>;
  employee_detail_row_ids?: Partial<Record<Employee, string[]>>;
  review_overlap_row_ids?: Record<string, string[]>;
};
type Action = { actor_id: Actor; row_id: string; expected_status: 'Approved' | 'Withdrawn' };
type ScenarioRecord = { cli_request_id?: string; checkpoint_id?: string; action_id?: string };
type Seed = {
  accounts: Account[]; leave_types: LeaveType[];
  cli: { command: string[]; argv_after_mode: string[]; csv_file: string; csv_headers: string[];
    mapping_files: Record<string, Record<string, string>> };
  unverified_employees: Record<string, string[]>;
  csv_rows: Record<string, CsvRow>; batches: Record<string, string[]>;
  cli_requests: Record<string, CliRequest>; cli_responses: Record<string, CliResponse>;
  portal: { actors: Record<Actor, string>; checkpoints: Record<string, Checkpoint>; actions: Record<string, Action> };
  scenarios: Record<string, Record<string, ScenarioRecord[]>>;
};

const e2e = resolve(__dirname, '..');
const root = resolve(e2e, '..');
const tmp = resolve(e2e, '.tmp');
const python = resolve(tmp, 'backend-venv/bin/python');
const seed: Seed = JSON.parse(readFileSync(resolve(e2e, 'fixtures/feat-003-tracker-cutover.seed.json'), 'utf8'));
const employeeMap = seed.cli.mapping_files['employees.json'];
const typeMap = seed.cli.mapping_files['types.json'];
const statusMap = seed.cli.mapping_files['statuses.json'];
const actorAccount = (actor: Actor) => seed.accounts.find(({ id }) => id === seed.portal.actors[actor])!;
const quoteCsv = (value: string) => `"${value.replaceAll('"', '""')}"`;

function cutoverScenario(page: Page, records: ScenarioRecord[], directory: string) {
  const cliRequests = records.flatMap(({ cli_request_id }) => cli_request_id ? [seed.cli_requests[cli_request_id]] : []);
  const checkpoints = records.flatMap(({ checkpoint_id }) => checkpoint_id ? [seed.portal.checkpoints[checkpoint_id]] : []);
  const actions = records.flatMap(({ action_id }) => action_id ? [seed.portal.actions[action_id]] : []);
  const ids = new Map<string, string>();
  let currentActor: Actor | undefined;

  async function signInAs(actor: Actor) {
    if (currentActor === actor) return;
    await page.context().clearCookies();
    const account = actorAccount(actor);
    if (actor === 'admin') await signInAdmin(page, account);
    else await signInEmployee(page, account);
    currentActor = actor;
  }

  function project(rowId: string, checkpoint: Checkpoint) {
    const row = seed.csv_rows[rowId];
    const { id, display_name } = seed.accounts.find(({ id }) => id === employeeMap[row.employee_identifier])!;
    const type = seed.leave_types.find(({ id }) => id === typeMap[row.leave_type])!;
    return {
      employee: { id, display_name }, leave_type: { id: type.id, label: type.label },
      start_date: row.start_date, end_date: row.end_date,
      status: checkpoint.status_overrides?.[rowId] ?? statusMap[row.status] as Status,
      source: 'legacy' as const, note: null,
    };
  }

  function request(rowId: string, checkpointIndex: number) {
    const id = ids.get(rowId);
    if (!id) throw new Error(`No request ID observed for ${rowId} in the employee's history`);
    return { ...project(rowId, checkpoints[checkpointIndex]), id };
  }

  async function historyFor(actor: Employee) {
    await signInAs(actor);
    await openHistory(page);
  }

  async function assertHistory(actor: Employee, checkpointIndex: number) {
    const checkpoint = checkpoints[checkpointIndex];
    const rows = checkpoint.history[actor];
    await expectRequestCount(page, rows.length);
    for (const rowId of rows) {
      const summary = { ...project(rowId, checkpoint), id: ids.get(rowId) };
      await expectHistoryEntry(page, summary);
      const link = requestLink(page, summary);
      await expect(link).toHaveAttribute('href', /^\/requests\/LR-[0-9a-f-]+$/i);
      const id = basename((await link.getAttribute('href'))!);
      if (summary.id) expect(id).toBe(summary.id);
      else ids.set(rowId, id);
    }
  }

  async function assertHistories(checkpointIndex: number) {
    for (const actor of ['riley', 'casey'] as const) {
      await historyFor(actor);
      await assertHistory(actor, checkpointIndex);
    }
  }

  async function assertQueue(checkpointIndex: number) {
    await signInAs('admin');
    await openQueue(page);
    await expectQueue(page, checkpoints[checkpointIndex].queue.map((rowId) => request(rowId, checkpointIndex)));
  }

  async function openReviewForAction(actionIndex: number, checkpointIndex: number) {
    const action = actions[actionIndex];
    const pending = request(action.row_id, checkpointIndex);
    await signInAs(action.actor_id);
    await openQueue(page);
    await openReview(page, pending);
    return pending;
  }

  async function approve(actionIndex: number) {
    const { expected_status } = actions[actionIndex];
    if (expected_status !== 'Approved') throw new Error('Expected a seeded approval action');
    await confirmDecision(page, expected_status);
  }

  async function withdraw(actionIndex: number, checkpointIndex: number) {
    const action = actions[actionIndex];
    if (action.actor_id === 'admin') throw new Error('Expected an employee withdrawal action');
    const pending = request(action.row_id, checkpointIndex);
    await historyFor(action.actor_id);
    await requestLink(page, pending).click();
    await openWithdrawal(page);
    await withdrawalDialog(page).getByRole('button', { name: 'Confirm', exact: true }).click();
    await expectOriginalDetails(page, pending, action.expected_status);
  }

  function run(index: number): Run {
    const input = cliRequests[index];
    const rowIds = seed.batches[input.batch_id];
    const runDir = mkdtempSync(resolve(directory, `${input.mode}-`));
    const reports = resolve(runDir, 'reports');
    mkdirSync(reports, { mode: 0o700 });
    chmodSync(reports, 0o700);
    const headers = seed.cli.csv_headers;
    const lines = rowIds.map((id) => headers.map((field) => quoteCsv(seed.csv_rows[id][field])).join(','));
    writeFileSync(resolve(runDir, seed.cli.csv_file), [headers.join(','), ...lines, ''].join('\n'));
    for (const [name, mappings] of Object.entries(seed.cli.mapping_files)) {
      writeFileSync(resolve(runDir, name), JSON.stringify(mappings));
    }
    const { operator } = JSON.parse(readFileSync(resolve(tmp, 'cutover-connections.json'), 'utf8'));
    const args = seed.cli.argv_after_mode.map((arg) =>
      arg === seed.cli.csv_file || Object.hasOwn(seed.cli.mapping_files, arg) ? resolve(runDir, arg) : arg);
    const result = spawnSync(python, [...seed.cli.command.slice(1), input.mode, ...args], {
      cwd: root, encoding: 'utf8', timeout: 15000,
      env: { ...process.env, PYTHONDONTWRITEBYTECODE: '1', CUTOVER_DATABASE_URL: operator,
        CUTOVER_OPERATOR_ID: actorAccount('admin').id, CUTOVER_REPORT_DIR: reports },
    });
    if (result.error) throw result.error;
    if (!result.stdout.trim()) throw new Error(`Cutover CLI produced no outcome: ${result.stderr}`);
    const stdout = JSON.parse(result.stdout);
    if (!/^[0-9a-f-]{36}$/i.test(stdout.run_id)) throw new Error('Cutover CLI did not return a run ID');
    const reportPath = resolve(reports, `${stdout.run_id}.json`);
    return {
      rowIds, expected: seed.cli_responses[input.expected_response_id], exitCode: result.status,
      stdout, report: JSON.parse(readFileSync(reportPath, 'utf8')),
    };
  }

  return { cliRequests, checkpoints, run, request, historyFor, assertHistory, assertHistories,
    assertQueue, openReviewForAction, approve, withdraw };
}

export const test = base.extend<{ cutover: ReturnType<typeof cutoverScenario> }>({
  baseURL: cutoverURL,
  cutover: async ({ page }, use, testInfo) => {
    testInfo.setTimeout(60000);
    const fac = testInfo.tags.find((tag) => tag.startsWith('@FAC-'))!.slice(1);
    const records = seed.scenarios[fac][testInfo.title];
    execFileSync(python, ['-m', 'e2e.support.cutover_database', 'reset'], {
      cwd: root, input: JSON.stringify({ accounts: seed.accounts, leave_types: seed.leave_types }),
      env: { ...process.env, PYTHONDONTWRITEBYTECODE: '1', E2E_INITIAL_PASSWORD: initialPassword },
    });
    const directory = mkdtempSync(resolve(tmp, 'cutover-input-'));
    try {
      await use(cutoverScenario(page, records, directory));
    } finally {
      rmSync(directory, { recursive: true, force: true });
    }
  },
});

export function expectReport({ exitCode, stdout, report, expected }: Run) {
  expect(exitCode, `CLI outcome: ${stdout.outcome}`).toBe(expected.exit_code);
  expect(stdout.outcome).toBe(expected.report.outcome);
  expect(report).toMatchObject({ ...expected.report, run_id: stdout.run_id });
}

export function expectReportRows({ rowIds, report, expected }: Run) {
  expect(report.rows).toHaveLength(rowIds.length);
  for (const [index, rowId] of rowIds.entries()) {
    expect(report.rows[index], rowId).toMatchObject({
      line: index + 2, outcome: expected.row_outcomes[rowId], ...expected.issues?.[rowId],
    });
  }
}

export function exportRows(cutover: ReturnType<typeof cutoverScenario>, cliIndex: number) {
  return seed.batches[cutover.cliRequests[cliIndex].batch_id].map((id) => seed.csv_rows[id]);
}

export { employeeMap, seed, statusMap, typeMap, type Run };

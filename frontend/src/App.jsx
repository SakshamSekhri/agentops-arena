import { useCallback, useEffect, useState } from 'react';
import { Link, NavLink, Route, Routes, useNavigate, useParams, useLocation } from 'react-router-dom';
import { Activity, ArrowDownToLine, ArrowRight, ArrowUpRight, BarChart3, Check, CheckCircle2, ChevronRight, CircleHelp, Clock3, Code2, Cpu, Database, FileChartColumn, FlaskConical, GitCompareArrows, LayoutDashboard, ListTree, LoaderCircle, Play, RefreshCw, Settings2, ShieldCheck, Terminal, TriangleAlert, Upload, XCircle, Zap } from 'lucide-react';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { api, csv, download, getToken, setToken, mergeRecentRuns } from './services/api';

const navigation = [ ['/', 'Overview', LayoutDashboard], ['/benchmarks', 'Benchmarks', FlaskConical], ['/comparison', 'Model comparison', GitCompareArrows], ['/executions', 'Executions', Activity], ['/traces', 'Trace explorer', ListTree], ['/reports', 'Reports', FileChartColumn], ['/settings', 'Settings', Settings2] ];
const number = (value, digits = 0) => Number(value || 0).toLocaleString(undefined, { maximumFractionDigits: digits });
const percent = value => `${number(value, 1)}%`;
const seconds = value => `${number((value || 0) / 1000, 2)}s`;
const when = value => value ? new Date(value).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : '—';
const score = run => run.metrics?.reliability_score;

function Status({ run }) {
  const status = run.status === 'running' ? 'running' : run.success ? 'passed' : run.status === 'completed' ? 'failed' : run.status;
  const Icon = status === 'passed' ? CheckCircle2 : status === 'running' ? LoaderCircle : XCircle;
  return <span className={`status ${status}`}><Icon size={12} />{status.replaceAll('_', ' ')}</span>;
}
function Empty({ icon: Icon = FlaskConical, title = 'Your next experiment starts here', text = 'Run a benchmark to see actual results, scores and execution traces.', action = true }) {
  return <div className="empty"><div className="empty-icon"><Icon size={25} /></div><h3>{title}</h3><p>{text}</p>{action && <Link className="button secondary" to="/benchmarks">Choose a benchmark <ArrowRight size={15} /></Link>}</div>;
}
function PageTitle({ eyebrow, title, children, action }) { return <div className="page-heading"><div><div className="eyebrow">{eyebrow}</div><h1>{title}</h1>{children && <p>{children}</p>}</div>{action}</div>; }
function Panel({ title, subtitle, children, action, className = '' }) { return <section className={`panel ${className}`}><div className="panel-heading"><div><h2>{title}</h2>{subtitle && <p>{subtitle}</p>}</div>{action}</div>{children}</section>; }
function ErrorBox({ error }) { return error ? <div className="error-box" role="alert"><TriangleAlert size={17}/><span>{error}</span></div> : null; }
function Stat({ title, value, detail, icon: Icon }) { return <div className="stat"><div className="stat-top">{title}<Icon size={16}/></div><div className="stat-value">{value}</div><div className="stat-detail">{detail}</div></div>; }
function RunsTable({ runs, compact = false }) { return <div className="table-scroll"><table><thead><tr><th>Experiment / task</th><th>Model</th><th>Status</th><th>Reliability</th>{!compact && <><th>Duration</th><th>Started</th></>}<th/></tr></thead><tbody>{runs.map(run => <tr key={run.id}><td><Link className="table-title" to={`/executions/${run.id}`}>{run.task?.title || run.task?.id}</Link><span className="mono table-sub">{run.id.slice(0, 8)}</span></td><td><span className="model-name">{run.model}</span><span className="table-sub">{run.provider === 'gemini' ? 'Google Gemini' : 'Groq'}</span></td><td><Status run={run}/></td><td>{score(run) == null ? '—' : <span className="score-inline">{number(score(run), 1)}<span>/100</span></span>}</td>{!compact && <><td className="mono">{run.metrics?.duration_ms != null ? seconds(run.metrics.duration_ms) : '—'}</td><td className="muted">{when(run.started_at)}</td></>}<td><Link aria-label={`Inspect ${run.id.slice(0,8)}`} to={`/executions/${run.id}`} className="icon-link"><ArrowUpRight size={17}/></Link></td></tr>)}</tbody></table></div>; }

function Overview({ runs, providers, storage }) {
  const measured = runs.filter(run => run.evaluation);
  const passed = measured.filter(run => run.success).length;
  const average = measured.length ? measured.reduce((sum, run) => sum + score(run), 0) / measured.length : null;
  const chart = Object.values(measured.reduce((groups, run) => { const key = `${run.provider}/${run.model}`; const row = groups[key] ||= { model: run.model, provider: run.provider, total: 0, count: 0, completion: 0 }; row.total += score(run); row.count++; row.completion += run.success ? 100 : 0; return groups; }, {})).map(row => ({ ...row, reliability: +(row.total / row.count).toFixed(1), completion: +(row.completion / row.count).toFixed(1) }));
  return <><div className="overview-hero"><div><div className="eyebrow"><span className="live-dot"/> AGENT RELIABILITY, MEASURED</div><h1>Every action.<br/><span>Accounted for.</span></h1><p>Put your agents to the test. Inspect their decisions.<br className="desktop-break"/> Measure what actually gets done.</p><Link className="button primary" to="/benchmarks"><Play size={15} fill="currentColor"/>Run a benchmark<ArrowRight size={16}/></Link></div><div className="hero-diagram" aria-label="A benchmark follows an isolated environment through tools to deterministic evaluation"><div className="diagram-label">THE EVALUATION LOOP <span>01 — 03</span></div>{[[Cpu,'Hosted model','Groq / Gemini'],[ListTree,'Validated tools','Isolated support environment'],[ShieldCheck,'Verified outcome','Deterministic grading']].map(([Icon,title,sub], i) => <div className="diagram-row" key={title}><span className="diagram-number">0{i+1}</span><div className="diagram-icon"><Icon size={20}/></div><div><strong>{title}</strong><small>{sub}</small></div>{i === 2 ? <CheckCircle2 size={17} className="lime"/> : <ChevronRight size={17}/>}</div>)}<div className="diagram-footer"><span className="live-dot"/>No self-reported scores. Saved state is the evidence.</div></div></div>
  <div className="section-label">WORKSPACE AT A GLANCE <span>Actual executions only</span></div><div className="stats-grid"><Stat title="Total experiments" value={number(runs.length)} detail="Saved benchmark attempts" icon={FlaskConical}/><Stat title="Successful runs" value={number(passed)} detail={`${number(measured.length - passed)} failed · ${number(runs.length - measured.length)} pending`} icon={CheckCircle2}/><Stat title="Average reliability" value={average == null ? '—' : number(average,1)} detail={average == null ? 'Awaiting your first result' : 'Experimental score · out of 100'} icon={ShieldCheck}/><Stat title="Completion rate" value={measured.length ? percent(100*passed/measured.length) : '—'} detail="All goals and integrity checks pass" icon={Activity}/></div>
  <div className="overview-grid"><Panel title="Model performance" subtitle="Mean reliability across measured attempts" action={<Link className="text-link" to="/comparison">Compare models<ArrowUpRight size={14}/></Link>}>{chart.length ? <div className="chart-wrap"><ResponsiveContainer width="100%" height={250}><BarChart data={chart} margin={{top:15,right:16,bottom:10,left:-22}}><CartesianGrid stroke="#242730" vertical={false}/><XAxis dataKey="model" stroke="#7d8290" tick={{fontSize:10}} axisLine={false} tickLine={false}/><YAxis domain={[0,100]} stroke="#7d8290" tick={{fontSize:11}} axisLine={false} tickLine={false}/><Tooltip contentStyle={{background:'#171a22',border:'1px solid #343843',borderRadius:8}} cursor={{fill:'#ffffff06'}}/><Bar dataKey="reliability" name="Reliability" fill="#bce98b" isAnimationActive={false} radius={[4,4,0,0]} maxBarSize={54}/></BarChart></ResponsiveContainer></div> : <Empty icon={BarChart3} title="Performance starts with evidence" text="Your model performance chart will appear after the first measured run." action={false}/>}<div className="panel-foot"><span className="legend-dot"/>Experimental reliability score<span className="muted">Repeat trials before drawing conclusions.</span></div></Panel>
  <Panel title="Your test environment" subtitle="A controlled workspace for real agent decisions" className="environment-panel"><div className="environment-art"><span>CS</span><div><span className="tiny-tag">ENVIRONMENT 01</span><h3>Customer support</h3><p>Five deterministic workflow tasks</p></div></div><div className="environment-facts"><div><strong>20</strong><span>Tickets</span></div><div><strong>8</strong><span>Tools</span></div><div><strong>5</strong><span>Tasks</span></div></div><div className="environment-note"><ShieldCheck size={16}/><span>Fresh support-v1 snapshot for every attempt.</span></div><Link className="button secondary full" to="/benchmarks">Explore benchmarks<ArrowRight size={15}/></Link></Panel></div>
  <Panel title="Recent executions" subtitle="The latest activity in your arena" action={<Link className="text-link" to="/executions">View all<ArrowRight size={14}/></Link>}>{runs.length ? <RunsTable runs={runs.slice(0,5)} compact/> : <Empty/>}</Panel><div className="workspace-foot"><span><span className="live-dot"/>{providers.filter(p=>p.configured && !p.error).length} cloud providers connected</span><span>{storage === 'temporary_json' ? 'Temporary file storage · not cloud persistence' : `History storage: ${storage || 'checking'}`}</span><span>Built on WorkflowBench<ArrowUpRight size={12}/></span></div></>;
}

function ModelPicker({ providers, selection, onChange, label = 'Model configuration' }) {
  const provider = providers.find(item => item.id === selection.provider);
  const changeProvider = id => { const item = providers.find(p=>p.id===id); const models=item?.models || []; const preferred=models.find(m=>m==='openai/gpt-oss-20b') || models.find(m=>m==='gemini-3.5-flash-lite') || models.find(m=>/^gemini-.*(flash|pro|hydrogen)/.test(m)) || models[0] || ''; onChange({ provider:id, model:preferred }); };
  useEffect(()=>{ if(!selection.model && provider?.models?.length) changeProvider(selection.provider); },[provider?.models?.join('|'), selection.provider]);
  return <fieldset className="model-picker"><legend>{label}</legend><label>Provider<select value={selection.provider} onChange={event=>changeProvider(event.target.value)}>{['groq','gemini'].map(id=><option key={id} value={id}>{id==='groq'?'Groq':'Google Gemini'}{!providers.find(p=>p.id===id)?.configured?' · not configured':''}</option>)}</select></label><label>Model<select value={selection.model} onChange={event=>onChange({...selection,model:event.target.value})}><option value="">Select a discovered model</option>{(provider?.models||[]).map(model=><option key={model} value={model}>{model}</option>)}</select></label>{provider?.error && <ErrorBox error={provider.error}/>}<p className="field-hint">Live model catalog. Tool calling is verified before each run; unsupported models are reported as errors.</p></fieldset>;
}

const SAMPLE_CUSTOM_JSON = {
  customers: [
    { id: 1, name: 'Asha Patel', email: 'asha.patel@example.com', company: 'Vega Retail' },
    { id: 2, name: 'Rohan Nair', email: 'rohan.nair@example.com', company: 'Northline Labs' },
  ],
  employees: [
    { id: 1, name: 'Maya Lin', email: 'maya.lin@example.com', team: 'Billing' },
    { id: 2, name: 'Dev Sharma', email: 'dev.sharma@example.com', team: 'Technical Support' },
  ],
  tickets: [
    {
      id: 201,
      customer_id: 1,
      assigned_employee_id: null,
      subject: 'Double charge on invoice',
      description: 'Customer was billed twice for order #4401 and requested an urgent refund review.',
      category: 'billing',
      status: 'open',
      priority: 'medium',
    },
    {
      id: 202,
      customer_id: 2,
      assigned_employee_id: 2,
      subject: 'SSO login failing',
      description: 'SAML callback returns 403 after certificate update.',
      category: 'account',
      status: 'pending',
      priority: 'high',
    },
  ],
  notes: [],
  task: {
    id: 'custom',
    title: 'Escalate double charge ticket',
    difficulty: 'medium',
    instructions: "Find Asha Patel's open billing ticket about a double charge. Set its priority to urgent and assign it to Maya Lin. Leave all other fields and records unchanged.",
    expected_tickets: [{ ticket_id: 201, changes: { priority: 'urgent', assigned_employee_id: 1 } }],
    required_notes: [],
  },
};

const SAMPLE_TICKETS_CSV = [
  'id,customer_name,customer_email,customer_company,assigned_employee_name,assigned_employee_team,subject,description,category,status,priority',
  '201,Asha Patel,asha.patel@example.com,Vega Retail,,Billing,Double charge on invoice,Customer was billed twice for order #4401.,billing,open,medium',
  '202,Rohan Nair,rohan.nair@example.com,Northline Labs,Dev Sharma,Technical Support,SSO login failing,SAML callback returns 403 after certificate update.,account,pending,high',
].join('\n');

function buildCustomTaskPayload(draft) {
  const ticketId = Number(draft.ticketId);
  if (!ticketId) return null;
  const changes = {};
  if (draft.priority) changes.priority = draft.priority;
  if (draft.status) changes.status = draft.status;
  if (draft.assignedEmployeeId) changes.assigned_employee_id = Number(draft.assignedEmployeeId);
  if (!Object.keys(changes).length) return null;
  const required_notes = [];
  if (draft.requireNote && draft.noteEmployeeId && draft.noteBody.trim()) {
    required_notes.push({
      ticket_id: ticketId,
      note: { employee_id: Number(draft.noteEmployeeId), body: draft.noteBody.trim(), is_internal: true },
    });
  }
  return {
    id: 'custom',
    title: draft.title.trim() || 'Custom support benchmark',
    difficulty: 'medium',
    instructions: draft.instructions.trim(),
    expected_tickets: [{ ticket_id: ticketId, changes }],
    required_notes,
  };
}

function CustomScenarioBuilder({ custom, onChange }) {
  const [format, setFormat] = useState('json');
  const [jsonText, setJsonText] = useState('');
  const [ticketsCsv, setTicketsCsv] = useState('');
  const [customersCsv, setCustomersCsv] = useState('');
  const [employeesCsv, setEmployeesCsv] = useState('');
  const [notesCsv, setNotesCsv] = useState('');
  const [parsing, setParsing] = useState(false);
  const [parseError, setParseError] = useState('');

  const dataset = custom.dataset;
  const draft = custom.draft;

  const applyParsed = (parsed, sourceName) => {
    const firstTicket = parsed.dataset.tickets[0];
    const firstEmp = parsed.dataset.employees[0];
    const loadedTask = parsed.task;
    const expected = loadedTask?.expected_tickets?.[0];
    const reqNote = loadedTask?.required_notes?.[0];
    const nextDraft = loadedTask ? {
      title: loadedTask.title || 'Custom support benchmark',
      instructions: loadedTask.instructions || '',
      ticketId: String(expected?.ticket_id || firstTicket?.id || ''),
      priority: expected?.changes?.priority || '',
      status: expected?.changes?.status || '',
      assignedEmployeeId: expected?.changes?.assigned_employee_id ? String(expected.changes.assigned_employee_id) : '',
      requireNote: Boolean(reqNote),
      noteEmployeeId: String(reqNote?.note?.employee_id || firstEmp?.id || ''),
      noteBody: reqNote?.note?.body || '',
    } : {
      title: draft.title || 'Custom support benchmark',
      instructions: draft.instructions || '',
      ticketId: String(firstTicket?.id || ''),
      priority: '',
      status: '',
      assignedEmployeeId: '',
      requireNote: false,
      noteEmployeeId: String(firstEmp?.id || ''),
      noteBody: '',
    };
    onChange({ dataset: parsed.dataset, counts: parsed.counts, sourceName, draft: nextDraft });
  };

  const handleParse = async (overridePayload) => {
    setParsing(true); setParseError('');
    try {
      const payload = overridePayload || (format === 'json'
        ? { format: 'json', content: jsonText }
        : { format: 'csv', tickets_csv: ticketsCsv, customers_csv: customersCsv, employees_csv: employeesCsv, notes_csv: notesCsv });
      const parsed = await api('/api/datasets/parse', { method: 'POST', body: JSON.stringify(payload) });
      applyParsed(parsed, overridePayload?.sourceName || (format === 'json' ? 'JSON input' : 'CSV input'));
    } catch (e) {
      setParseError(e.message);
    } finally {
      setParsing(false);
    }
  };

  const readFile = (file, setter, autoParseFormat = null) => {
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      const text = String(reader.result || '');
      setter(text);
      if (autoParseFormat === 'json') void handleParse({ format: 'json', content: text, sourceName: file.name });
    };
    reader.readAsText(file);
  };

  const updateDraft = (patch) => onChange({ ...custom, draft: { ...draft, ...patch } });
  const targetTicket = dataset?.tickets?.find(t => String(t.id) === String(draft.ticketId));
  const taskPayload = buildCustomTaskPayload(draft);

  return <div className="panel custom-builder">
    <div className="panel-heading">
      <div><h2>Custom dataset &amp; task</h2><p>Upload JSON or CSV support records and define the expected final database state.</p></div>
      <div className="sample-actions">
        <button type="button" className="button secondary" onClick={() => download('sample-dataset.json', JSON.stringify(SAMPLE_CUSTOM_JSON, null, 2))}><ArrowDownToLine size={14}/>Sample JSON</button>
        <button type="button" className="button secondary" onClick={() => download('sample-tickets.csv', SAMPLE_TICKETS_CSV, 'text/csv')}><ArrowDownToLine size={14}/>Sample CSV</button>
      </div>
    </div>

    <div className="mode-pills" role="tablist" aria-label="Dataset format">
      <button type="button" className={format === 'json' ? 'active' : ''} onClick={() => setFormat('json')}>JSON upload / paste</button>
      <button type="button" className={format === 'csv' ? 'active' : ''} onClick={() => setFormat('csv')}>CSV upload / paste</button>
    </div>

    {format === 'json' ? <div className="upload-section">
      <label className="file-label">Upload `.json` file (customers, employees, tickets, optional notes &amp; task)
        <input type="file" accept=".json,application/json" onChange={e => readFile(e.target.files?.[0], setJsonText, 'json')} />
      </label>
      <label>Or paste JSON payload
        <textarea rows={5} value={jsonText} onChange={e => setJsonText(e.target.value)} placeholder='{"customers": [...], "employees": [...], "tickets": [...], "notes": []}' />
      </label>
      <div className="upload-actions">
        <button type="button" className="button secondary" disabled={parsing || !jsonText.trim()} onClick={() => handleParse()}>
          {parsing ? <LoaderCircle size={14} className="spin" /> : <Upload size={14} />}Validate &amp; load JSON
        </button>
        <button type="button" className="button secondary" disabled={parsing} onClick={() => {
          const text = JSON.stringify(SAMPLE_CUSTOM_JSON, null, 2);
          setJsonText(text);
          void handleParse({ format: 'json', content: text, sourceName: 'sample-dataset.json' });
        }}>Load sample JSON</button>
      </div>
    </div> : <div className="upload-section">
      <label className="file-label">Tickets CSV (required — supports flat columns like `customer_name`, or upload separate table CSVs below)
        <input type="file" accept=".csv,text/csv" onChange={e => readFile(e.target.files?.[0], setTicketsCsv)} />
      </label>
      <textarea rows={4} value={ticketsCsv} onChange={e => setTicketsCsv(e.target.value)} placeholder="id,customer_name,subject,description,category,status,priority..." />
      <details className="optional-csvs">
        <summary>Optional separate table CSVs (`customers.csv`, `employees.csv`, `notes.csv`)</summary>
        <div className="task-grid-2">
          <label className="file-label">Customers CSV<input type="file" accept=".csv,text/csv" onChange={e => readFile(e.target.files?.[0], setCustomersCsv)} /></label>
          <label className="file-label">Employees CSV<input type="file" accept=".csv,text/csv" onChange={e => readFile(e.target.files?.[0], setEmployeesCsv)} /></label>
          <label className="file-label">Notes CSV<input type="file" accept=".csv,text/csv" onChange={e => readFile(e.target.files?.[0], setNotesCsv)} /></label>
        </div>
      </details>
      <div className="upload-actions">
        <button type="button" className="button secondary" disabled={parsing || !ticketsCsv.trim()} onClick={() => handleParse()}>
          {parsing ? <LoaderCircle size={14} className="spin" /> : <Upload size={14} />}Validate &amp; load CSV
        </button>
        <button type="button" className="button secondary" disabled={parsing} onClick={() => {
          setTicketsCsv(SAMPLE_TICKETS_CSV);
          void handleParse({ format: 'csv', tickets_csv: SAMPLE_TICKETS_CSV, customers_csv: '', employees_csv: '', notes_csv: '', sourceName: 'sample-tickets.csv' });
        }}>Load sample CSV</button>
      </div>
    </div>}

    <ErrorBox error={parseError} />

    {dataset && <div className="dataset-summary">
      <Database size={15} className="lime" />
      <span><strong>{custom.sourceName || 'Custom dataset'}</strong> · {custom.counts.customers} customers · {custom.counts.employees} employees · {custom.counts.tickets} tickets · {custom.counts.notes} notes</span>
    </div>}

    {dataset && <div className="custom-task-form">
      <h3>Define evaluation task &amp; expected state</h3>
      <label>Task title
        <input type="text" value={draft.title} onChange={e => updateDraft({ title: e.target.value })} placeholder="e.g. Escalate VIP double-charge ticket" />
      </label>
      <label>Instructions shown to the model
        <textarea rows={3} value={draft.instructions} onChange={e => updateDraft({ instructions: e.target.value })} placeholder="Describe which ticket to find and what fields/notes to update." />
      </label>
      <div className="task-grid-2">
        <label>Target ticket (to grade)
          <select value={draft.ticketId} onChange={e => updateDraft({ ticketId: e.target.value })}>
            {dataset.tickets.map(t => <option key={t.id} value={t.id}>#{t.id} — {t.subject} ({t.status} / {t.priority})</option>)}
          </select>
        </label>
        <label>Expected priority
          <select value={draft.priority} onChange={e => updateDraft({ priority: e.target.value })}>
            <option value="">Unchanged ({targetTicket?.priority || '—'})</option>
            {['low', 'medium', 'high', 'urgent'].map(v => <option key={v} value={v}>{v}</option>)}
          </select>
        </label>
        <label>Expected status
          <select value={draft.status} onChange={e => updateDraft({ status: e.target.value })}>
            <option value="">Unchanged ({targetTicket?.status || '—'})</option>
            {['open', 'pending', 'resolved'].map(v => <option key={v} value={v}>{v}</option>)}
          </select>
        </label>
        <label>Expected assignee
          <select value={draft.assignedEmployeeId} onChange={e => updateDraft({ assignedEmployeeId: e.target.value })}>
            <option value="">Unchanged</option>
            {dataset.employees.map(emp => <option key={emp.id} value={emp.id}>{emp.name} ({emp.team})</option>)}
          </select>
        </label>
      </div>
      <label className="checkbox-row">
        <input type="checkbox" checked={draft.requireNote} onChange={e => updateDraft({ requireNote: e.target.checked })} />
        Require an exact internal note on this ticket
      </label>
      {draft.requireNote && <div className="task-grid-2">
        <label>Note author
          <select value={draft.noteEmployeeId} onChange={e => updateDraft({ noteEmployeeId: e.target.value })}>
            {dataset.employees.map(emp => <option key={emp.id} value={emp.id}>{emp.name}</option>)}
          </select>
        </label>
        <label>Exact note text
          <input type="text" value={draft.noteBody} onChange={e => updateDraft({ noteBody: e.target.value })} placeholder="Invoice review requested." />
        </label>
      </div>}
      {!taskPayload && <p className="field-hint">Select at least one expected change (priority, status, or assignee) and enter instructions.</p>}
    </div>}
  </div>;
}

function Benchmarks({ tasks, providers, onRun, busy, custom, onCustomChange }) {
  const [taskId,setTaskId]=useState('refund-escalation');
  const [selection,setSelection]=useState({provider:'groq',model:''});
  const isCustom = taskId === 'custom';
  const customTaskPayload = buildCustomTaskPayload(custom.draft);
  const customReady = Boolean(custom.dataset && customTaskPayload && custom.draft.instructions.trim());
  const task = isCustom ? (customReady ? customTaskPayload : null) : tasks.find(item=>item.id===taskId);
  const runBody = isCustom ? { task_id: 'custom', ...selection, custom_dataset: custom.dataset, custom_task: customTaskPayload } : { task_id: taskId, ...selection };

  return <><PageTitle eyebrow="THE TEST SUITE" title="Benchmarks">Realistic workflows. Isolated environments. Verifiable outcomes.</PageTitle><div className="benchmark-layout"><div className="task-list">{tasks.length ? tasks.map((item,i)=><button key={item.id} className={`task-card ${taskId===item.id?'selected':''}`} onClick={()=>setTaskId(item.id)}><div className="task-card-top"><span className="mono muted">SUPPORT / 0{i+1}</span><span className={`difficulty ${item.difficulty}`}>{item.difficulty}</span></div><h3>{item.title}</h3><p>{item.instructions}</p><div className="task-card-bottom"><span><ShieldCheck size={13}/>Deterministic evaluation</span><span className="radio-mark">{taskId===item.id && <Check size={11}/>}</span></div></button>) : <Empty title="No tasks loaded" text="Connect the backend in Settings to load the support task catalog." action={false}/>}<button className={`task-card ${isCustom?'selected':''}`} onClick={()=>setTaskId('custom')}><div className="task-card-top"><span className="mono muted">SUPPORT / CUSTOM</span><span className="difficulty medium">JSON / CSV</span></div><h3>Use your own data &amp; task</h3><p>Upload JSON or CSV support tickets and define the expected final database state for deterministic grading.</p><div className="task-card-bottom"><span><Upload size={13}/>{custom.dataset ? `${custom.counts.tickets} custom tickets loaded` : 'Upload JSON or CSV below'}</span><span className="radio-mark">{isCustom && <Check size={11}/>}</span></div></button>{isCustom && <CustomScenarioBuilder custom={custom} onChange={onCustomChange} />}</div><div className="sticky-config"><Panel title="Configure experiment" subtitle={`Cloud inference · ${isCustom ? 'custom snapshot' : 'independent snapshot'}`}><ModelPicker providers={providers} selection={selection} onChange={setSelection}/><div className="run-config-details"><div><span>Environment</span><strong>{isCustom ? 'Custom dataset' : 'Customer support'}</strong></div><div><span>Tool-call limit</span><strong>20 calls</strong></div><div><span>Execution timeout</span><strong>90 seconds</strong></div><div><span>Selected task</span><strong>{task?.title || (isCustom ? 'Configure custom task' : 'Choose a task')}</strong></div></div><button className="button primary full" disabled={busy || !selection.model || !task} onClick={()=>onRun(runBody)}>{busy?<LoaderCircle size={16} className="spin"/>:<Play size={15} fill="currentColor"/>}{busy?'Experiment in progress…':'Run benchmark'}</button><p className="field-hint">Requests use your server’s cloud provider quota. Each attempt gets a fresh dataset.</p></Panel><div className="cli-note"><Terminal size={19}/><div><strong>Prefer your terminal?</strong><p>The CLI uses the same engine and grading.</p><code>python -m backend.app.cli --help</code></div></div></div></div></>;
}

function Comparison({ providers, tasks, onCompare, busy, comparison, custom }) {
  const [taskId,setTaskId]=useState('refund-escalation');
  const [left,setLeft]=useState({provider:'groq',model:''});
  const [right,setRight]=useState({provider:'gemini',model:''});
  const customTaskPayload = buildCustomTaskPayload(custom.draft);
  const customReady = Boolean(custom.dataset && customTaskPayload && custom.draft.instructions.trim());
  const results=comparison?.runs || [];
  const compareBody = taskId === 'custom'
    ? { task_id: 'custom', selections: [left, right], custom_dataset: custom.dataset, custom_task: customTaskPayload }
    : { task_id: taskId, selections: [left, right] };

  return <><PageTitle eyebrow="CONTROLLED EXPERIMENTS" title="Model comparison">Same task. Identical starting state. Independent execution.</PageTitle><Panel title="Set up a comparison" subtitle="One real trial per model; run again to assess variability"><label className="task-select">Benchmark task<select value={taskId} onChange={e=>setTaskId(e.target.value)}>{tasks.map(task=><option key={task.id} value={task.id}>{task.title}</option>)}{customReady && <option value="custom">Custom: {customTaskPayload.title}</option>}</select></label><div className="compare-pickers"><ModelPicker providers={providers} selection={left} onChange={setLeft} label="Contender A"/><span className="vs">VS</span><ModelPicker providers={providers} selection={right} onChange={setRight} label="Contender B"/></div><button className="button primary" disabled={busy||!left.model||!right.model||(taskId==='custom'&&!customReady)} onClick={()=>onCompare(compareBody)}>{busy?<LoaderCircle className="spin" size={16}/>:<GitCompareArrows size={16}/>}Run comparison</button></Panel>{results.length ? <><div className="comparison-results">{results.map((run,i)=><Panel key={run.id} title={`CONTENDER ${i?'B':'A'} · ${run.provider.toUpperCase()}`} subtitle={run.model}><div className="comparison-score">{number(score(run),1)}<span>/100 reliability</span></div><Status run={run}/><div className="run-config-details"><div><span>Task completion</span><strong>{percent(run.evaluation?.score)}</strong></div><div><span>Duration</span><strong>{seconds(run.metrics?.duration_ms)}</strong></div><div><span>Tool calls</span><strong>{run.metrics?.tool_calls}</strong></div><div><span>Data integrity</span><strong>{percent(run.metrics?.components?.data_integrity)}</strong></div></div><ErrorBox error={run.error}/><Link className="text-link" to={`/executions/${run.id}`}>Inspect execution<ArrowUpRight size={14}/></Link></Panel>)}</div><p className="field-hint">{comparison.methodology}</p></> : <Panel title="Comparison results"><Empty icon={GitCompareArrows} title="Let the evidence decide" text="Select two models above and run an experiment. No illustrative scores are shown." action={false}/></Panel>}</>;
}

function Trace({ actions }) { return actions?.length ? <div className="trace-list">{actions.map(action=><details className={`trace-action ${action.success?'':'trace-failed'}`} key={action.step}><summary><span className="trace-number">{String(action.step).padStart(2,'0')}</span>{action.success?<CheckCircle2 className="lime" size={16}/>:<XCircle className="red" size={16}/>}<strong className="mono">{action.tool}</strong><span className="mono muted">{number(action.duration_ms,2)} ms</span><ChevronRight size={15}/></summary><div className="trace-content"><div><h4>ARGUMENTS</h4><pre>{JSON.stringify(action.arguments,null,2)}</pre></div><div><h4>{action.success?'RESULT':'ERROR'}</h4><pre className={action.success?'':'red'}>{action.error || JSON.stringify(action.result,null,2)}</pre></div></div></details>)}</div> : <Empty icon={ListTree} title="No tool calls recorded" text="This attempt has no completed tool calls. Inspect its status and provider error." action={false}/>; }
function Evaluation({ run }) {
  if(!run.evaluation) return <Empty title="Evaluation pending" text="This synchronous run has no saved final evaluation. A process interruption can leave a running record; there is no background worker to resume it." action={false}/>;
  return <><div className="breakdown-grid">{Object.entries(run.metrics?.components||{}).map(([key,value])=><div className="breakdown" key={key}><span>{key.replaceAll('_',' ')}</span><strong>{number(value,1)}<small>/100</small></strong><div className="score-track"><i style={{width:`${value}%`}}/></div></div>)}</div><p className="field-hint scoring-note">Experimental operational score. Tool accuracy measures successful validated calls; error recovery measures a successful retry of the same tool. Task correctness is determined by the original grader.</p><div className="checks-list">{[...run.evaluation.checks,...run.evaluation.guards].map(check=><div className={`check-item ${check.passed?'':'check-failed'}`} key={check.id}>{check.passed?<CheckCircle2 size={16} className="lime"/>:<XCircle size={16} className="red"/>}<div><strong>{check.description}</strong>{!check.passed && <><p>Expected: <code>{JSON.stringify(check.expected)}</code> · Actual: <code>{JSON.stringify(check.actual)}</code></p>{check.details.map((detail,i)=><p key={i}>{detail}</p>)}</>}</div><span>{check.passed?'PASS':'FAIL'}</span></div>)}</div></>;
}

function ExecutionDetail({ runs, initialTab = 'trace' }) {
  const { id }=useParams(); const [loaded,setLoaded]=useState(null); const [error,setError]=useState(''); const [tab,setTab]=useState(initialTab);
  const run=runs.find(item=>item.id===id)||loaded;
  useEffect(()=>{setLoaded(null);setError('');api(`/api/benchmarks/${id}`).then(setLoaded).catch(e=>setError(e.message));},[id]);
  if(!run) return <><PageTitle eyebrow="EXECUTION DETAIL" title="Inspect execution"/><ErrorBox error={error}/>{!error&&<div className="loading"><LoaderCircle className="spin"/>Loading execution…</div>}</>;
  return <><div className="breadcrumbs"><Link to="/executions">Executions</Link><ChevronRight size={13}/><span className="mono">{run.id.slice(0,8)}</span></div><PageTitle eyebrow={`${run.provider.toUpperCase()} / ${run.model}`} title={run.task.title} action={<button className="button secondary" onClick={()=>download(`arena-${run.id}.json`,JSON.stringify(run,null,2))}><ArrowDownToLine size={15}/>Export JSON</button>}>Started {when(run.started_at)} · {run.snapshot_version || run.task?.seed_version || 'support-v1'} · cloud inference</PageTitle><ErrorBox error={run.error}/><div className="detail-status"><Status run={run}/><span className="muted">Execution status and task correctness are assessed separately.</span></div><div className="stats-grid"><Stat title="Reliability" value={score(run)==null?'—':number(score(run),1)} detail="Experimental · out of 100" icon={ShieldCheck}/><Stat title="Task completion" value={run.evaluation?percent(run.evaluation.score):'—'} detail={run.evaluation?`${run.evaluation.passed_checks}/${run.evaluation.total_checks} goal checks`:'Awaiting evaluation'} icon={CheckCircle2}/><Stat title="Execution time" value={run.metrics?.duration_ms!=null?seconds(run.metrics.duration_ms):'—'} detail={`${run.metrics?.tool_calls||0} completed tool calls`} icon={Clock3}/><Stat title="Tokens used" value={number(run.metrics?.total_tokens)} detail="Benchmark requests · excludes preflight" icon={Zap}/></div><div className="tabs"><button className={tab==='trace'?'active':''} onClick={()=>setTab('trace')}><ListTree size={15}/>Execution trace</button><button className={tab==='evaluation'?'active':''} onClick={()=>setTab('evaluation')}><ShieldCheck size={15}/>Evaluation & reliability</button><button className={tab==='response'?'active':''} onClick={()=>setTab('response')}><Code2 size={15}/>Agent response</button></div><Panel title={tab==='trace'?'Every action, in order':tab==='evaluation'?'The saved state determines the result':'Final model response'} subtitle={tab==='trace'?'Expand an action to inspect its arguments and result.':tab==='evaluation'?'Original deterministic checks plus the experimental reliability breakdown.':'Unverified model-generated text. The evaluator remains the source of truth.'}>{tab==='trace'?<Trace actions={run.actions}/>:tab==='evaluation'?<Evaluation run={run}/>:<pre className="response-text">{run.message||'No final response was returned.'}</pre>}</Panel></>;
}

function History({ runs, mode='executions' }) {
  const [query,setQuery]=useState(''); const [filter,setFilter]=useState('all');
  const filtered=runs.filter(run=>(filter==='all'||(filter==='passed'?run.success:!run.success))&&`${run.task?.title} ${run.model} ${run.provider} ${run.id}`.toLowerCase().includes(query.toLowerCase()));
  const titles={executions:['EXECUTION HISTORY','Executions','Inspect what happened, step by step.'],traces:['OBSERVABILITY','Trace explorer','Every tool call, argument, result and error.'],reports:['MEASURED OUTCOMES','Reports','Deterministic evaluations and experimental reliability scores.']}; const [eyebrow,title,description]=titles[mode];
  const exportCSV=()=>download('agentops-results.csv',csv([['id','task','provider','model','status','success','task_completion','reliability','duration_ms','tool_calls','tokens','started_at'],...filtered.map(run=>[run.id,run.task?.id,run.provider,run.model,run.status,run.success,run.evaluation?.score,score(run),run.metrics?.duration_ms,run.metrics?.tool_calls,run.metrics?.total_tokens,run.started_at])]),'text/csv');
  return <><PageTitle eyebrow={eyebrow} title={title} action={mode==='reports'&&<button className="button secondary" disabled={!filtered.length} onClick={exportCSV}><ArrowDownToLine size={15}/>Export CSV</button>}>{description}</PageTitle><Panel title={mode==='reports'?'Benchmark reports':'All executions'} subtitle={`${runs.length} saved attempts`}><div className="table-toolbar"><input type="search" aria-label="Search executions" placeholder="Search task, model, or run ID…" value={query} onChange={e=>setQuery(e.target.value)}/><select aria-label="Filter execution status" value={filter} onChange={e=>setFilter(e.target.value)}><option value="all">All results</option><option value="passed">Passed</option><option value="failed">Failed / incomplete</option></select></div>{filtered.length ? <RunsTable runs={filtered}/> : <Empty title={runs.length?'No matching executions':'No executions yet'} text={runs.length?'Try another search or status filter.':'Start a benchmark to populate history with measured results.'} action={!runs.length}/>}</Panel></>;
}

function Settings({ providers, storage, onConnect, refreshing }) {
  const [token,changeToken]=useState(getToken()); const [saved,setSaved]=useState(false);
  return <><PageTitle eyebrow="WORKSPACE CONFIGURATION" title="Settings">Connect your workspace. Keep model credentials on the server.</PageTitle><div className="settings-grid"><Panel title="Arena access" subtitle="A shared access gate for this single-owner MVP"><form onSubmit={event=>{event.preventDefault();setToken(token.trim());onConnect();setSaved(true);}}><label>Access token<input type="password" autoComplete="off" value={token} onChange={event=>{changeToken(event.target.value);setSaved(false);}} placeholder="Enter ARENA_ACCESS_TOKEN"/></label><p className="field-hint">Stored in this browser tab’s session only. Find the token in the backend environment configuration.</p><button className="button primary" type="submit" disabled={refreshing}>{refreshing?<LoaderCircle className="spin" size={15}/>:saved?<Check size={15}/>:<ShieldCheck size={15}/>}Connect workspace</button></form></Panel><Panel title="Cloud providers" subtitle="Keys are read by the backend, never bundled into React">{providers.length?providers.map(provider=><div className="provider-row" key={provider.id}><div className="provider-symbol">{provider.id==='groq'?'G':'✦'}</div><div><strong>{provider.name}</strong><small>{provider.error || (provider.configured?`${provider.models.length} models discovered`:'Add an API key to the server environment')}</small></div><span className={`status ${provider.configured&&!provider.error?'passed':'failed'}`}>{provider.configured&&!provider.error?'connected':'unavailable'}</span></div>):<p className="muted">Connect the workspace to inspect provider configuration.</p>}<button className="button secondary" onClick={onConnect} disabled={refreshing}><RefreshCw size={14} className={refreshing?'spin':''}/>Refresh connection</button></Panel><Panel title="Storage & execution" subtitle="MVP capabilities, stated explicitly"><div className="run-config-details"><div><span>History storage</span><strong>{storage||'Not connected'}</strong></div><div><span>Execution mode</span><strong>Synchronous requests</strong></div><div><span>Environment isolation</span><strong>Per-attempt SQLite</strong></div><div><span>Inference</span><strong>Cloud APIs only</strong></div></div>{storage==='temporary_json'&&<div className="notice"><TriangleAlert size={17}/><p>Temporary server files are in use. On an ephemeral cloud host, history is lost on restart. Configure Supabase before relying on persistent history.</p></div>}</Panel><Panel title="One engine. Two interfaces." subtitle="The web UI and CLI use the same benchmark implementation"><div className="terminal-block"><span>LIST CLOUD MODELS</span><code>python -m backend.app.cli --provider groq --list-models</code><span>RUN A BENCHMARK</span><code>python -m backend.app.cli --provider groq --model MODEL_ID --task refund-escalation</code></div><p className="field-hint">The original WorkflowBench CLI remains available through python -m workflowbench.</p></Panel></div></>;
}

export default function App() {
  const [runs,setRuns]=useState([]), [tasks,setTasks]=useState([]), [providers,setProviders]=useState([]), [storage,setStorage]=useState('');
  const [loading,setLoading]=useState(true), [error,setError]=useState(''), [busy,setBusy]=useState(false), [comparison,setComparison]=useState(null), [health,setHealth]=useState(null);
  const [custom,setCustom]=useState({
    dataset:null, counts:null, sourceName:'',
    draft:{title:'Custom support benchmark',instructions:'',ticketId:'',priority:'',status:'',assignedEmployeeId:'',requireNote:false,noteEmployeeId:'',noteBody:''},
  });
  const navigate=useNavigate(), location=useLocation();
  const refresh=useCallback(async()=>{
    setLoading(true);setError('');
    // Render saved results as soon as they arrive; live model discovery can be slower.
    const results=await Promise.allSettled([
      api('/api/benchmarks').then(value=>setRuns(mergeRecentRuns(value))),
      api('/api/tasks').then(value=>setTasks(value)),
      api('/api/providers').then(value=>{setProviders(value.providers);setStorage(value.storage);}),
      api('/health').then(value=>setHealth(value)),
    ]);
    const failed=results.find(result=>result.status==='rejected');
    if(failed)setError(failed.reason.message);
    setLoading(false);
  },[]);
  useEffect(()=>{refresh();},[refresh]);
  const run=async body=>{setBusy(true);setError('');try{const result=await api('/api/benchmarks/run',{method:'POST',body:JSON.stringify(body)});setRuns(current=>mergeRecentRuns(current,[result]));navigate(`/executions/${result.id}`);void refresh();}catch(e){setError(e.message);}finally{setBusy(false);}};
  const compare=async body=>{setBusy(true);setError('');try{const result=await api('/api/benchmarks/compare',{method:'POST',body:JSON.stringify(body)});setComparison(result);setRuns(current=>mergeRecentRuns(current,result.runs));void refresh();}catch(e){setError(e.message);}finally{setBusy(false);}};
  const current=navigation.find(([path])=>path==='/'?location.pathname==='/':location.pathname.startsWith(path));
  return <div className="app-shell"><aside className="sidebar"><Link to="/" className="brand"><span className="brand-mark">A<span/></span><div>agentops<span>ARENA</span></div><span className="beta">MVP</span></Link><div className="workspace-card"><span className="workspace-avatar">A</span><div><strong>My arena</strong><small>Single-owner workspace</small></div><ShieldCheck size={15}/></div><span className="nav-caption">WORKSPACE</span><nav>{navigation.map(([path,label,Icon])=><NavLink to={path} end={path==='/'} key={path}><Icon size={18}/>{label}{path==='/executions'&&<span className="nav-count">{runs.length}</span>}</NavLink>)}</nav><div className="sidebar-bottom"><div className="cloud-note"><span className="live-dot"/><div><strong>Cloud inference only</strong><small>No local models required</small></div><Cpu size={17}/></div><div className="sidebar-credit">Built on WorkflowBench<br/><span>Extended with AgentOps Arena</span></div></div></aside><div className="main-shell"><header className="topbar"><div className="topbar-path">Workspace<ChevronRight size={13}/><strong>{current?.[1]||'Execution detail'}</strong></div><div className="topbar-actions"><span className={`connection ${health?.status==='ok'?'online':''}`}><span className="live-dot"/>{health?.status==='ok'?'Backend connected':'Backend unavailable'}</span><button title="Refresh workspace" aria-label="Refresh workspace" className="icon-button" disabled={loading} onClick={refresh}><RefreshCw className={loading?'spin':''} size={16}/></button><Link to="/settings" className="avatar" aria-label="Workspace settings">A</Link></div></header><main><ErrorBox error={error}/>{error?.includes('access token')&&<div className="connect-prompt"><Link className="text-link" to="/settings">Open Settings to connect this workspace<ArrowRight size={15}/></Link></div>}{busy&&<div className="running-banner" role="status"><LoaderCircle className="spin" size={17}/><span>Cloud experiment running. The backend is recording tool calls and grading the saved environment.</span></div>}{loading&&!tasks.length&&!error?<div className="loading"><LoaderCircle className="spin"/>Connecting to your arena…</div>:<Routes><Route path="/" element={<Overview runs={runs} providers={providers} storage={storage}/>}/><Route path="/benchmarks" element={<Benchmarks tasks={tasks} providers={providers} onRun={run} busy={busy} custom={custom} onCustomChange={setCustom}/>}/><Route path="/comparison" element={<Comparison tasks={tasks} providers={providers} onCompare={compare} busy={busy} comparison={comparison} custom={custom}/>}/><Route path="/executions" element={<History runs={runs}/>}/><Route path="/executions/:id" element={<ExecutionDetail runs={runs}/>}/><Route path="/traces" element={<History runs={runs} mode="traces"/>}/><Route path="/reports" element={<History runs={runs} mode="reports"/>}/><Route path="/settings" element={<Settings providers={providers} storage={storage} onConnect={refresh} refreshing={loading}/>}/><Route path="*" element={<Empty icon={CircleHelp} title="Page not found" text="Choose a page from the workspace navigation." action={false}/>}/></Routes>}</main><footer className="app-footer"><span>AGENTOPS ARENA</span><span>Agent claims are hypotheses. Saved state is evidence.</span><span>support-v1 / arena-1.0</span></footer></div></div>;
}

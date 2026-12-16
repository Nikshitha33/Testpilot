import { useEffect, useState, type ReactNode } from 'react'
import axios from 'axios'
import { Activity, AlertTriangle, ArrowRight, Check, ChevronDown, Clock3, Code2, FileUp, FlaskConical, Gauge, GitCompareArrows, Layers3, LoaderCircle, Play, Plus, RefreshCw, ShieldCheck, Sparkles, Terminal, X } from 'lucide-react'
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

const api = axios.create({ baseURL: import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8000' })
type Project = { id: number; name: string }
type Environment = { id: number; name: string; base_url: string }
type Specification = { id: number; title: string; version: string }
type Endpoint = { id: number; method: string; path: string; summary: string; auth_required: boolean }
type TestCase = { id: number; name: string; fingerprint: string; category: string; priority: string; method: string; path: string; expected_status: number | null }
type Execution = { id: number; status: string; started_at: string; result_counts: Record<string, number>; total: number }
type Result = { id: number; case_id: number; name: string; category: string; method: string; path: string; status: string; expected_status: number | null; actual_status: number | null; response_time_ms: number | null; errors: string[]; request: object; response: object }
type Metrics = { total_projects: number; total_executions: number; total_test_results: number; passed: number; failed: number; errors: number; pass_percentage: number; average_response_time_ms: number; regression_count: number; recent_executions: Execution[] }
type Finding = { id: number; classification: string; evidence: Record<string, unknown> }
type Page = 'Overview' | 'Test workspace' | 'Executions' | 'Regressions'

export default function Dashboard() {
  const [page, setPage] = useState<Page>('Overview')
  const [projects, setProjects] = useState<Project[]>([])
  const [projectId, setProjectId] = useState<number | ''>('')
  const [environments, setEnvironments] = useState<Environment[]>([])
  const [environmentId, setEnvironmentId] = useState<number | ''>('')
  const [specifications, setSpecifications] = useState<Specification[]>([])
  const [specificationId, setSpecificationId] = useState<number | ''>('')
  const [endpoints, setEndpoints] = useState<Endpoint[]>([])
  const [suiteId, setSuiteId] = useState<number | ''>('')
  const [cases, setCases] = useState<TestCase[]>([])
  const [selected, setSelected] = useState<number[]>([])
  const [category, setCategory] = useState('all')
  const [runs, setRuns] = useState<Execution[]>([])
  const [activeRun, setActiveRun] = useState<Execution | null>(null)
  const [results, setResults] = useState<Result[]>([])
  const [resultFilter, setResultFilter] = useState('all')
  const [baseline, setBaseline] = useState<number | ''>('')
  const [findings, setFindings] = useState<Finding[]>([])
  const [limitations, setLimitations] = useState<string[]>([])
  const [metrics, setMetrics] = useState<Metrics | null>(null)
  const [projectName, setProjectName] = useState('Commerce API checks')
  const [environmentName, setEnvironmentName] = useState('Local demo')
  const [baseUrl, setBaseUrl] = useState('http://127.0.0.1:8000/demo')
  const [allowedHost, setAllowedHost] = useState('127.0.0.1')
  const [file, setFile] = useState<File | null>(null)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')

  async function load() {
    try {
      const [p, m, r] = await Promise.all([api.get<Project[]>('/api/projects'), api.get<Metrics>('/api/analytics/overview'), api.get<Execution[]>('/api/executions')])
      setProjects(p.data); setMetrics(m.data); setRuns(r.data)
      if (!projectId && p.data[0]) setProjectId(p.data[0].id)
    } catch (reason) { setError(errorText(reason)) }
  }
  useEffect(() => { void load() }, [])
  useEffect(() => {
    if (!projectId) { setEnvironments([]); setSpecifications([]); setEndpoints([]); setSuiteId(''); setCases([]); return }
    void Promise.all([api.get<Environment[]>(`/api/projects/${projectId}/environments`), api.get<Specification[]>(`/api/projects/${projectId}/specifications`)]).then(async ([e, s]) => {
      setEnvironments(e.data); setSpecifications(s.data)
      if (e.data[0]) setEnvironmentId(e.data[0].id)
      if (s.data[0]) { setSpecificationId(s.data[0].id); setEndpoints((await api.get<Endpoint[]>(`/api/specifications/${s.data[0].id}/endpoints`)).data) }
      else { setSpecificationId(''); setEndpoints([]) }
    }).catch((reason) => setError(errorText(reason)))
  }, [projectId])

  async function action(fn: () => Promise<void>) {
    setBusy(true); setError(''); setNotice('')
    try { await fn() } catch (reason) { setError(errorText(reason)) } finally { setBusy(false) }
  }
  async function createProject() {
    await action(async () => { const { data } = await api.post<Project>('/api/projects', { name: projectName }); setProjects((list) => [data, ...list]); setProjectId(data.id); setNotice(`Created ${data.name}`) })
  }
  async function createEnvironment() {
    if (!projectId) { setError('Create or select a project first.'); return }
    await action(async () => { const { data } = await api.post<Environment>(`/api/projects/${projectId}/environments`, { name: environmentName, base_url: baseUrl, allowed_hosts: [allowedHost] }); setEnvironments((list) => [...list, data]); setEnvironmentId(data.id); setNotice('Authorized environment registered') })
  }
  async function upload() {
    if (!projectId || !file) { setError('Select a project and an OpenAPI file.'); return }
    await action(async () => {
      const body = new FormData(); body.append('file', file)
      const { data } = await api.post<Specification>(`/api/projects/${projectId}/specifications`, body)
      setSpecifications((list) => [data, ...list.filter((item) => item.id !== data.id)]); setSpecificationId(data.id)
      const inventory = await api.get<Endpoint[]>(`/api/specifications/${data.id}/endpoints`); setEndpoints(inventory.data); setFile(null); setNotice(`Analyzed ${inventory.data.length} operations`)
    })
  }
  async function generate() {
    if (!specificationId) { setError('Upload a specification first.'); return }
    await action(async () => { const { data } = await api.post<{ id: number }>(`/api/specifications/${specificationId}/generate-tests`); const response = await api.get<TestCase[]>(`/api/suites/${data.id}/cases`); setSuiteId(data.id); setCases(response.data); setSelected(response.data.map((item) => item.id)); setNotice(`${response.data.length} deterministic cases generated`) })
  }
  async function run() {
    if (!suiteId || !environmentId || !selected.length) { setError('Select an authorized environment and at least one case.'); return }
    await action(async () => { const { data } = await api.post<Execution>('/api/executions', { suite_id: suiteId, environment_id: environmentId, case_ids: selected, performance_threshold_ms: 1500 }); setActiveRun(data); await loadResults(data.id); await load(); setPage('Executions'); setNotice(`Execution #${data.id} completed`) })
  }
  async function loadResults(id: number) {
    const [runResponse, resultResponse] = await Promise.all([api.get<Execution>(`/api/executions/${id}`), api.get<Result[]>(`/api/executions/${id}/results`)]); setActiveRun(runResponse.data); setResults(resultResponse.data)
  }
  async function compare() {
    if (!activeRun || !baseline) { setError('Choose a baseline execution.'); return }
    await action(async () => { const { data } = await api.post<{ findings: Finding[]; limitations: string[] }>(`/api/executions/${activeRun.id}/compare`, { baseline_execution_id: baseline }); setFindings(data.findings); setLimitations(data.limitations); setPage('Regressions'); await load() })
  }
  async function selectSpec(id: number) {
    setSpecificationId(id); setCases([]); setSuiteId('')
    try { setEndpoints((await api.get<Endpoint[]>(`/api/specifications/${id}/endpoints`)).data) } catch (reason) { setError(errorText(reason)) }
  }
  function toggleCase(id: number) { setSelected((ids) => ids.includes(id) ? ids.filter((value) => value !== id) : [...ids, id]) }
  const visibleCases = cases.filter((item) => category === 'all' || item.category === category)
  const visibleResults = results.filter((item) => resultFilter === 'all' || item.status.toLowerCase() === resultFilter)

  return <div className="shell">
    <aside className="sidebar"><div className="brand"><div className="brand-icon"><FlaskConical size={18}/></div><div><b>testpilot</b><small>QUALITY ENGINEERING</small></div></div><div className="workspace-label">WORKSPACE</div><button className="workspace-name" onClick={() => document.getElementById('project-select')?.focus()}>{projects.find((item) => item.id === projectId)?.name ?? 'Choose project'}<ChevronDown size={14}/></button><nav><div className="nav-caption">MONITOR</div>{(['Overview','Executions','Regressions','Test workspace'] as Page[]).map((label, index) => <button key={label} onClick={() => setPage(label)} className={`nav-link ${page === label ? 'active' : ''}`}><span>{[<Activity/>,<Clock3/>,<GitCompareArrows/>,<Layers3/>][index]}</span>{label}{label === 'Executions' && runs.length > 0 && <em>{runs.length}</em>}</button>)}</nav><div className="sidebar-bottom"><span className="online-dot"/> Local development<a href="http://127.0.0.1:8000/docs" target="_blank" rel="noreferrer"><Code2 size={14}/> API documentation <ArrowRight size={13}/></a></div></aside>
    <main className="main"><header className="topbar"><div><span>TestPilot</span><i>/</i><b>{page}</b></div><div className="top-right"><span className="local-chip"><span className="online-dot"/> LOCAL</span><button className="icon-btn" title="Refresh data" onClick={() => void load()}><RefreshCw size={15}/></button><span className="user-mark">TP</span></div></header>
      {(error || notice) && <div className={`notice ${error ? 'notice-error' : ''}`}>{error ? <AlertTriangle size={15}/> : <Check size={15}/>}<span>{error || notice}</span><button onClick={() => {setError('');setNotice('')}} aria-label="Dismiss"><X size={14}/></button></div>}
      <div className="content">
        {page === 'Overview' && <><div className="page-head"><div><label>QUALITY SIGNAL · LIVE DATA</label><h1>Quality overview</h1><p>A grounded view of API verification activity.</p></div><button className="button secondary" onClick={() => setPage('Executions')}><Clock3 size={15}/>Execution history<ArrowRight size={14}/></button></div><div className="metrics">{metric('TEST RESULTS',metrics?.total_test_results,'violet',<FlaskConical/>,`${metrics?.total_executions ?? 0} execution runs`)}{metric('PASS RATE',metrics ? `${metrics.pass_percentage}%` : '—','mint',<Check/>,`${metrics?.passed ?? 0} passed · ${metrics?.failed ?? 0} failed`)}{metric('AVG RESPONSE',metrics ? `${metrics.average_response_time_ms} ms` : '—','blue',<Gauge/>,'Measured responses')}{metric('NEW REGRESSIONS',metrics?.regression_count,'amber',<GitCompareArrows/>,'Baseline-confirmed findings')}</div><div className="overview-grid"><section className="panel chart-panel"><div className="panel-title"><div><label>RUN HISTORY</label><h2>Results per execution</h2></div><span className="legend"><i className="legend-green"/>Passed <i className="legend-red"/>Failed</span></div>{runs.length ? <div className="chart"><ResponsiveContainer width="100%" height="100%"><AreaChart data={[...runs].reverse().map((item) => ({run:`#${item.id}`,passed:item.result_counts.PASSED ?? 0,failed:item.result_counts.FAILED ?? 0}))} margin={{top:12,right:8,left:-20,bottom:0}}><defs><linearGradient id="passFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#65d5b2" stopOpacity={.3}/><stop offset="95%" stopColor="#65d5b2" stopOpacity={0}/></linearGradient><linearGradient id="failFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#fa7e83" stopOpacity={.24}/><stop offset="95%" stopColor="#fa7e83" stopOpacity={0}/></linearGradient></defs><CartesianGrid stroke="#2a323b" strokeDasharray="3 6" vertical={false}/><XAxis dataKey="run" tick={{fill:'#82909b',fontSize:10}} axisLine={false} tickLine={false}/><YAxis allowDecimals={false} tick={{fill:'#82909b',fontSize:10}} axisLine={false} tickLine={false}/><Tooltip contentStyle={{background:'#171c22',border:'1px solid #39424b',borderRadius:5,color:'#edf2f5'}}/><Area dataKey="passed" type="monotone" stroke="#65d5b2" fill="url(#passFill)" strokeWidth={2}/><Area dataKey="failed" type="monotone" stroke="#fa7e83" fill="url(#failFill)" strokeWidth={2}/></AreaChart></ResponsiveContainer></div> : <div className="empty-chart"><Activity size={20}/>Execution trend appears after the first run.</div>}</section><section className="panel recent-panel"><div className="panel-title"><div><label>LATEST ACTIVITY</label><h2>Recent executions</h2></div></div>{runs.slice(0,5).map((item) => <button className="recent-row" key={item.id} onClick={() => {void loadResults(item.id);setPage('Executions')}}><Terminal size={15}/><span><b>Execution #{item.id}</b><small>{new Date(item.started_at).toLocaleString()}</small></span><i className={`status status-${item.status.toLowerCase()}`}>{item.status.replaceAll('_',' ')}</i><small>{item.result_counts.PASSED ?? 0} pass · {item.result_counts.FAILED ?? 0} fail</small></button>)}{runs.length === 0 && <Empty icon={<Clock3/>} title="No executions yet" detail="Run a generated suite to create actual history."/>}</section></div><div className="footnote"><ShieldCheck size={14}/>All metrics are calculated from persisted executions. AI does not alter test outcomes.</div></>}

        {page === 'Test workspace' && <><div className="page-head"><div><label>TEST DESIGN & EXECUTION</label><h1>Test workspace</h1><p>Import a contract, review scenarios, and run against an authorized target.</p></div><span className="engine-badge"><ShieldCheck size={14}/>Deterministic engine</span></div><div className="workflow"><section className="panel form-panel"><PanelTitle number="01" title="Project & environment" icon={<Layers3/>}/><label className="field-label">Active project</label><select id="project-select" value={projectId} onChange={(event) => setProjectId(Number(event.target.value)||'')}><option value="">Select project</option>{projects.map((item)=><option key={item.id} value={item.id}>{item.name}</option>)}</select><div className="inline-form"><input aria-label="New project name" value={projectName} onChange={(event)=>setProjectName(event.target.value)}/><button className="button secondary" onClick={()=>void createProject()} disabled={busy}><Plus size={14}/>Create</button></div><div className="divider"/><label className="field-label">Authorized target</label><select value={environmentId} onChange={(event)=>setEnvironmentId(Number(event.target.value)||'')}><option value="">Select environment</option>{environments.map((item)=><option key={item.id} value={item.id}>{item.name} · {item.base_url}</option>)}</select><details className="details"><summary>Register a test environment</summary><div className="details-form"><input aria-label="Environment name" value={environmentName} onChange={(event)=>setEnvironmentName(event.target.value)}/><input aria-label="Environment base URL" value={baseUrl} onChange={(event)=>setBaseUrl(event.target.value)}/><input aria-label="Allowed host" value={allowedHost} onChange={(event)=>setAllowedHost(event.target.value)}/><small>Local targets require <code>TESTPILOT_ALLOW_LOCALHOST=true</code>. Credentials are runtime-only.</small><button className="button secondary" onClick={()=>void createEnvironment()} disabled={busy}><ShieldCheck size={14}/>Register target</button></div></details></section><section className="panel form-panel"><PanelTitle number="02" title="API specification" icon={<FileUp/>}/><label className="field-label">Specification version</label><select value={specificationId} onChange={(event)=>void selectSpec(Number(event.target.value))}><option value="">Select specification</option>{specifications.map((item)=><option key={item.id} value={item.id}>{item.title} · {item.version}</option>)}</select><div className="upload-row"><label className="file-input"><FileUp size={15}/><span>{file?.name ?? 'Choose OpenAPI JSON or YAML'}</span><input type="file" accept=".json,.yaml,.yml" onChange={(event)=>setFile(event.target.files?.[0] ?? null)}/></label><button className="button secondary" onClick={()=>void upload()} disabled={busy||!file}><FileUp size={14}/>Upload</button></div><div className="endpoint-list"><div className="endpoint-heading">ENDPOINT INVENTORY <span>{endpoints.length} operations</span></div>{endpoints.slice(0,6).map((item)=><div className="endpoint-row" key={item.id}><Method value={item.method}/><code>{item.path}</code>{item.auth_required&&<ShieldCheck size={13} className="auth-icon"/>}</div>)}{!endpoints.length&&<div className="empty-small">Upload a valid contract to inspect operations</div>}{endpoints.length>6&&<small className="more">+ {endpoints.length-6} more operations</small>}</div></section></div><section className="panel cases-panel"><div className="cases-head"><PanelTitle number="03" title="Generated scenarios" icon={<Sparkles/>}/><div className="case-actions"><div className="segmented">{['all','positive','negative','boundary'].map((value)=><button key={value} className={category===value?'selected':''} onClick={()=>setCategory(value)}>{cap(value)}</button>)}</div><button className="button secondary" onClick={()=>void generate()} disabled={busy||!specificationId}><Sparkles size={14}/>Generate cases</button></div></div>{cases.length===0?<Empty icon={<FlaskConical/>} title="No scenarios generated" detail="Upload a specification, then generate deterministic cases."/>:<><div className="case-toolbar"><label><input type="checkbox" checked={visibleCases.length>0&&visibleCases.every(item=>selected.includes(item.id))} onChange={(event)=>setSelected(event.target.checked?[...new Set([...selected,...visibleCases.map(item=>item.id)])]:selected.filter(id=>!visibleCases.some(item=>item.id===id)))}/>Select visible</label><span>{selected.length} selected · {cases.length} total</span></div><div className="table-wrap"><table><thead><tr><th></th><th>SCENARIO</th><th>OPERATION</th><th>CATEGORY</th><th>EXPECTED</th><th>PRIORITY</th></tr></thead><tbody>{visibleCases.map(item=><tr key={item.id}><td><input type="checkbox" aria-label={`Select ${item.name}`} checked={selected.includes(item.id)} onChange={()=>toggleCase(item.id)}/></td><td><b>{item.name}</b><small>{item.fingerprint.slice(0,12)}</small></td><td><Method value={item.method}/><code>{item.path}</code></td><td><span className={`category category-${item.category}`}>{item.category}</span></td><td>{item.expected_status?`HTTP ${item.expected_status}`:<span className="faint">Not specified</span>}</td><td>{item.priority}</td></tr>)}</tbody></table></div><div className="run-bar"><span><ShieldCheck size={15}/>Restricted to the selected registered environment.</span><button className="button primary" onClick={()=>void run()} disabled={busy||!environmentId||!selected.length}>{busy?<LoaderCircle className="spin" size={15}/>:<Play size={14} fill="currentColor"/>}Run {selected.length} selected</button></div></>}</section></>}

        {page === 'Executions' && <><div className="page-head"><div><label>PERSISTED RUNS</label><h1>Execution history</h1><p>Inspect observed HTTP status, response time, and redacted request evidence.</p></div>{activeRun&&<button className="button secondary" onClick={()=>setPage('Regressions')}><GitCompareArrows size={15}/>Compare baseline</button>}</div><div className="history-layout"><section className="panel run-list"><div className="panel-title"><div><label>RUNS</label><h2>{runs.length} recorded</h2></div></div>{runs.map((item)=><button className={`run-card ${activeRun?.id===item.id?'run-active':''}`} key={item.id} onClick={()=>void loadResults(item.id)}><b>Execution #{item.id}</b><i className={`status status-${item.status.toLowerCase()}`}>{item.status.replaceAll('_',' ')}</i><small>{new Date(item.started_at).toLocaleString()}</small><span>{item.result_counts.PASSED??0} passed · {item.result_counts.FAILED??0} failed · {item.total} total</span></button>)}</section><section className="panel result-panel"><div className="panel-title"><div><label>RESULTS</label><h2>{activeRun?`Execution #${activeRun.id}`:'Select an execution'}</h2></div>{activeRun&&<div className="segmented">{['all','passed','failed','error','inconclusive'].map(value=><button key={value} className={resultFilter===value?'selected':''} onClick={()=>setResultFilter(value)}>{cap(value)}</button>)}</div>}</div>{visibleResults.map(item=><details className="result" key={item.id}><summary><span className={`result-indicator ${item.status.toLowerCase()}`}>{item.status==='PASSED'?<Check size={13}/>:<AlertTriangle size={13}/>}</span><span className="result-name"><b>{item.name}</b><small><Method value={item.method}/><code>{item.path}</code></small></span><code>{item.actual_status?`HTTP ${item.actual_status}`:'No response'}</code><small>{item.response_time_ms==null?'—':`${item.response_time_ms.toFixed(0)} ms`}</small></summary><div className="result-detail"><p>Expected HTTP {item.expected_status??'not specified'} · Actual HTTP {item.actual_status??'none'} · {item.status}</p>{item.errors.map((error,index)=><p className="error-line" key={index}>{error}</p>)}<div className="evidence"><Evidence title="REQUEST · REDACTED" value={item.request}/><Evidence title="RESPONSE · REDACTED" value={item.response}/></div></div></details>)}{!visibleResults.length&&<Empty icon={<Terminal/>} title={activeRun?'No results match this filter':'No execution selected'} detail="Select a recorded execution to inspect individual outcomes."/>}</section></div></>}

        {page === 'Regressions' && <><div className="page-head"><div><label>EXPLICIT BASELINE COMPARISON</label><h1>Regression reports</h1><p>Classifications reflect how a stable test fingerprint changed between persisted runs.</p></div><span className="engine-badge"><GitCompareArrows size={14}/>Baseline required</span></div><section className="panel compare-panel"><div className="compare-copy"><div className="compare-icon"><GitCompareArrows size={19}/></div><div><h2>Compare executions</h2><p>Existing failures are distinguished from tests that newly fail or recover.</p></div></div><div className="compare-controls"><label>Current execution<select value={activeRun?.id??''} onChange={(event)=>{const id=Number(event.target.value);if(id)void loadResults(id)}}><option value="">Select current run</option>{runs.map(item=><option key={item.id} value={item.id}>Execution #{item.id}</option>)}</select></label><ArrowRight size={16}/><label>Baseline<select value={baseline} onChange={(event)=>setBaseline(Number(event.target.value)||'')}><option value="">Choose baseline</option>{runs.filter(item=>item.id!==activeRun?.id).map(item=><option key={item.id} value={item.id}>Execution #{item.id} · {new Date(item.started_at).toLocaleDateString()}</option>)}</select></label><button className="button primary" onClick={()=>void compare()} disabled={busy||!activeRun||!baseline}>{busy?<LoaderCircle className="spin" size={14}/>:<GitCompareArrows size={14}/>}Compare</button></div></section>{limitations.length>0&&<div className="limitations"><AlertTriangle size={15}/><div><b>Comparison limitations</b>{limitations.map(item=><p key={item}>{item}</p>)}</div></div>}<div className="findings-title"><div><label>FINDINGS</label><h2>Comparison results</h2></div><span>{findings.length} findings</span></div>{findings.length?findings.map(item=><article className="finding" key={item.id}><AlertTriangle size={16}/><div><b>{item.classification}</b><small>Test {String(item.evidence.fingerprint??'').slice(0,14)} · {String(item.evidence.previous_status??'none')} → {String(item.evidence.current_status)}</small></div><code>#{item.id}</code></article>):<Empty icon={<GitCompareArrows/>} title="No comparison findings" detail="Select two persisted runs to see baseline classifications."/>}</>}
      </div>
    </main>
  </div>
}

function metric(label: string, value: string|number|undefined, color: string, icon: ReactNode, detail: string) { return <article className="metric" key={label}><div><span>{label}</span><i className={`metric-icon ${color}`}>{icon}</i></div><b>{value??'—'}</b><small>{detail}</small></article> }
function PanelTitle({number,title,icon}:{number:string;title:string;icon:ReactNode}) { return <div className="section-title"><span>{number}</span><i>{icon}</i><h2>{title}</h2></div> }
function Method({value}:{value:string}) { return <span className={`method method-${value.toLowerCase()}`}>{value}</span> }
function Empty({icon,title,detail}:{icon:ReactNode;title:string;detail:string}) { return <div className="empty"><i>{icon}</i><b>{title}</b><span>{detail}</span></div> }
function Evidence({title,value}:{title:string;value:object}) { return <div className="evidence-card"><b>{title}</b><pre>{JSON.stringify(value,null,2)}</pre></div> }
function errorText(reason: unknown) { return axios.isAxiosError(reason)?reason.response?.data?.detail??reason.message:reason instanceof Error?reason.message:'Unexpected error' }
function cap(value:string) { return value.charAt(0).toUpperCase()+value.slice(1) }
"""Exercise the complete bundled dashboard through its controls and rendered views."""

import json
import shutil
import subprocess
import unittest
from html.parser import HTMLParser

from fastapi.testclient import TestClient

from router_monitor.config import MonitorConfig
from router_monitor.presentation.dashboard import create_dashboard
from router_monitor.target import RouterTarget


class DashboardParser(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.elements = []
        self.scripts = []
        self.script = None
        self.script_id = None
        self.select = None
        self.feed(source)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        element = {"attrs": attrs, "options": []}
        self.elements.append(element)
        if tag == "select":
            self.select = element
        elif tag == "option" and self.select is not None:
            self.select["options"].append(attrs.get("value", ""))
        elif tag == "script":
            self.script = ""
            self.script_id = attrs.get("id")

    def handle_endtag(self, tag):
        if tag == "select":
            self.select = None
        elif tag == "script":
            self.scripts.append({"id": self.script_id, "code": self.script})
            self.script = None

    def handle_data(self, data):
        if self.script is not None:
            self.script += data


HARNESS = r"""
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const elements = new Map();
class Element {
  constructor(attrs = {}, options = []) {
    this.attrs = attrs;
    this.id = attrs.id;
    this.dataset = Object.fromEntries(Object.entries(attrs)
      .filter(([key]) => key.startsWith('data-'))
      .map(([key, value]) => [key.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase()), value]));
    this.options = options.map(value => ({value}));
    this.value = options[0] ?? '';
    this.hidden = 'hidden' in attrs;
    this.listeners = {};
    this.children = [];
    this.textContent = '';
    this.html = '';
    if (attrs.id) elements.set(attrs.id, this);
  }
  set innerHTML(html) {
    this.html = html;
    this.children = [];
    for (const tag of html.matchAll(/<[^/!][^>]*>/g)) {
      const attrs = Object.fromEntries([...tag[0].matchAll(/([\w-]+)="([^"]*)"/g)].map(m => [m[1], m[2]]));
      if (attrs.id || Object.keys(attrs).some(key => key.startsWith('data-'))) this.children.push(new Element(attrs));
    }
  }
  get innerHTML() { return this.html; }
  addEventListener(event, handler) { this.listeners[event] = handler; }
  trigger(event, details = {}) { return (this.listeners[event] ?? this['on' + event])?.({target: this, preventDefault(){}, ...details}); }
  setAttribute(key, value) { this.attrs[key] = String(value); }
  getAttribute(key) { return this.attrs[key] ?? null; }
  removeAttribute(key) { delete this.attrs[key]; }
  checkValidity() { const n = Number(this.value); return this.value !== '' && Number.isFinite(n) && n >= Number(this.attrs.min ?? '-Infinity') && n <= Number(this.attrs.max ?? 'Infinity'); }
  append(...children) { this.children.push(...children); }
  replaceChildren(...options) { this.options = options; this.children = options; this.value = options[0]?.value ?? ''; }
  showModal() { this.open = true; }
  close() { this.open = false; this.trigger('close'); }
  focus() { document.activeElement = this; this.focused = true; }
}
const staticElements = input.elements.map(item => new Element(item.attrs, item.options));
const allElements = () => [...staticElements, ...staticElements.flatMap(element => element.children)];
const root = {dataset: {}};
const document = {
  documentElement: root,
  createElement: () => new Element(),
  addEventListener(event, callback) {this[event] = callback;},
  getElementById: id => elements.get(id) ?? null,
  querySelectorAll: selector => allElements().filter(element => selector.slice(1, -1) in element.attrs),
};
const stored = input.stored;
const media = {matches: input.dark, addEventListener(event, handler) { this.handler = handler; }};
const fixture = {
  snapshot: {
    ts: '2026-10-25 12:00:00', router_url: 'http://router:2730', age_seconds: 0,
    prom_ok: true, registry_ok: true,
    summary: {workers: 3, healthy_workers: 1, unhealthy_workers: 2, healthy_ranks: 16, ranks: 24,
      metrics_workers: 2, tps: 1500, running: 3, waiting: 0, hit_pct: 30, ttft_mean_ms: 5,
      kv_pct: 25, swa_pct: 10, itl_ms: 1, prefill_tokens: 0, retract_rate: 0, abort_rate: 0,
      health_missing_workers: 1, batch_hit_min_pct: 10, coverage: {running: 2, gen_tps: 2},
      balance: {minimum: 1, maximum: 2, max_mean: 1.3}},
    by_model_stats: {
      a: {workers: 1, tps: 500, running: 1, waiting: 0, ttft_mean_ms: 4, itl_ms: 0.8,
        prefill_tokens: 100, retract_rate: 0, abort_rate: 0, kv_pct: 25, swa_pct: 10,
        unhealthy_workers: 0, health_missing_workers: 0, success_pct: 100, hit_pct: 20, batch_hit_min_pct: 10},
      b: {workers: 2, tps: 1000, running: 2, waiting: 3, ttft_mean_ms: 8, itl_ms: 2,
        prefill_tokens: 300, retract_rate: 0.5, abort_rate: 1, kv_pct: 70, swa_pct: 50,
        healthy_workers: 0, unhealthy_workers: 2, unknown_workers: 0, health_missing_workers: 1,
        success_pct: 80, hit_pct: 80, batch_hit_min_pct: 20},
    },
    worker_rows: [
      {url: 'http://healthy:4563', model: 'a', status: 'healthy', metrics_ok: true, healthy_ranks: 8, ranks: 8},
      {url: 'http://warning:4563', model: 'b', status: 'unhealthy', metrics_ok: true, healthy_ranks: 8, ranks: 8,
        success_pct: 70, dp_metrics: [{rank: '0', gen_tps: 1000}], counter_window: {seconds: 2}},
      {url: 'http://unavailable:4563', model: 'b', status: 'unhealthy', metrics_ok: false, healthy_ranks: 0, ranks: 8},
    ],
  },
  failed: null,
  requests: [],
};
fixture.history = [0, 2].map(offset => ({at: 1792900800 + offset,
  by_model: fixture.snapshot.by_model_stats}));
// Snapshot age advances with the simulated timers, independent of chart rendering time.
let now = fixture.history.at(-1).at * 1000;
let nextTimer = 0;
const timers = new Map();
const intervals = [];
fixture.fleet = [
  {name: 'first', interval: 2, snapshot: fixture.snapshot},
  {name: 'second & "quoted"', interval: 5, snapshot: structuredClone(fixture.snapshot)},
  {name: 'cold', interval: 1, snapshot: {age_seconds: null}},
];
const context = {
  URL, document, matchMedia: () => media,
  Date: class extends Date { static now() { return now; } },
  ResizeObserver: class { observe() {} },
  getComputedStyle: () => ({columnGap: '12px', getPropertyValue: key => {
    const light = root.dataset.theme === 'light';
    return ({
      '--text': light ? '#23364b' : '#e2eaf3', '--muted': light ? '#66788c' : '#93a4ba',
      '--panel': light ? '#fff' : '#111a27', '--inset': light ? '#f7f9fc' : '#0d1521',
      '--line': light ? '#dbe3ed' : '#243247', '--blue': light ? '#286ac0' : '#79b8ff',
      '--orange': '#dc6222', '--lime': '#729116', '--green': '#6ad4b1', '--purple': '#bd9bfa', '--amber': '#edbd74', '--red': '#f48b98', '--cyan': '#76cdd6',
    })[key];
  }}),
  localStorage: {
    getItem: key => {if (input.blocked) throw Error('blocked'); return stored[key] ?? null;},
    setItem: (key, value) => {if (input.blocked) throw Error('blocked'); stored[key] = value;},
  },
  Option: function(text, value) {return Object.assign(new Element(), {text, value});},
  setTimeout: (callback, delay) => {timers.set(++nextTimer, {callback, delay}); return nextTimer;},
  clearTimeout: id => timers.delete(id), setInterval(callback, delay) { intervals.push({callback, delay}); }, AbortController,
  fetch: async (path, options) => {
    fixture.requests.push(path);
    if (path === '/fleet') return {ok: true, json: async () => structuredClone(fixture.fleet)};
    if (path.startsWith('/settings/keepalive')) {
      if (options.method === 'PUT') fixture.keepalive.settings = JSON.parse(options.body);
      return {ok: true, json: async () => fixture.keepalive};
    }
    if (fixture.failed === 'all' || fixture.failed === 'history' && path.startsWith('/history')) throw Error('offline');
    if (path.startsWith('/history')) {
      if (!path.includes('&router=')) return {ok: true, json: async () => fixture.history};
      const params = new URL(path, 'http://test').searchParams;
      const name = params.get('router');
      if (name === fixture.failedRouter) throw Error('offline');
      const samples = fixture.byRouter?.get(name) ?? (name === 'cold' ? [] : fixture.history);
      return {ok: true, json: async () => samples.slice(-Number(params.get('n')))};
    }
    return {ok: true, json: async () => structuredClone(fixture.snapshot)};
  },
};
vm.createContext(context);
// Use ECharts' actual SVG SSR renderer; only its DOM attachment is adapted.
delete context.document;
vm.runInContext(input.scripts.find(script => script.id === 'echarts-vendor').code, context);
context.document = document;
context.echarts.setPlatformAPI({measureText: text => ({width: String(text).length * 6})});
const renderedCharts = new Map();
const nativeInit = context.echarts.init;
context.echarts.init = (element, theme, options) => {
  const chart = nativeInit(null, theme, {...options, ssr: true, width: 360, height: 240});
  chart.getDom = () => element;
  const setOption = chart.setOption.bind(chart);
  chart.setOption = (...args) => {
    setOption(...args);
    element.innerHTML = chart.renderToSVGString();
  };
  renderedCharts.set(element.attrs.id, chart);
  return chart;
};
context.echarts.getInstanceByDom = element => renderedCharts.get(element.attrs.id);
if (input.editor) {
  context.window = {
    parent: {postMessage(data) {this.ready = data.type;}}, location: {href: 'http://127.0.0.1:8899/?embed=vscode&lang=zh-CN&theme=dark'},
    addEventListener(event, callback) {this[event] = callback;},
  };
}
const initialGlobals = Object.keys(context).sort();
for (const script of input.scripts)
  if (script.id !== 'echarts-vendor') vm.runInContext(script.code, context);
const flush = () => new Promise(resolve => setImmediate(resolve));
(async () => {
  await flush();
  const $ = id => elements.get(id);
  const unavailable = (name = '') => allElements().find(e => e.dataset.unavailable === encodeURIComponent(name));
  const choices = key => allElements().filter(e => e.dataset.workerFilter === key);
  const choice = (key, value) => choices(key).find(e => e.dataset.value === encodeURIComponent(value));
  const workerButton = url => allElements().find(element => element.dataset.worker === encodeURIComponent(url));
  const tick = async (delay = Number($('interval').value) * 1000) => {
    const scheduled = [...timers].find(([, timer]) => timer.delay === delay);
    assert.ok(scheduled, `Expected a ${delay}ms timer, found ${[...timers.values()].map(t => t.delay)}`);
    const [id, timer] = scheduled;
    timers.delete(id);
    now += delay;
    await timer.callback();
    await flush();
  };
  ASSERTIONS
  for (const chart of renderedCharts.values()) chart.dispose();
  console.log('passed');
})().catch(error => {console.error(error); process.exitCode = 1;});
"""


@unittest.skipUnless(shutil.which("node"), "Node.js is needed to exercise the dashboard")
class DashboardTests(unittest.TestCase):
    @staticmethod
    def render_dashboard(name, *, multiple=False, selected=None):
        config = MonitorConfig(host="router", interval=2, history_window=5)
        names = ["first", 'second & "quoted"', "cold"] if multiple else [name]
        app = create_dashboard({key: RouterTarget(config) for key in names})
        with TestClient(app) as client:
            response = client.get("/", params={"router": selected} if selected else None)
            response.raise_for_status()
            return DashboardParser(response.text)

    @classmethod
    def setUpClass(cls):
        cls.dashboard = cls.render_dashboard("")

    def evaluate(
        self, assertions, *, stored=None, blocked=False, dark=False, router="", multiple=False, selected=None, editor=False
    ):
        dashboard = (
            self.render_dashboard(router, multiple=multiple, selected=selected) if router or multiple else self.dashboard
        )
        result = subprocess.run(
            ["node", "-e", HARNESS.replace("ASSERTIONS", assertions)],
            input=json.dumps({
                "elements": dashboard.elements,
                "scripts": dashboard.scripts,
                "stored": stored or {},
                "blocked": blocked,
                "dark": dark,
                "editor": editor,
            }),
            text=True,
            capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr[-8000:])

    def test_webview_follows_editor_without_changing_browser_preferences(self):
        self.evaluate(
            """
assert.equal(root.dataset.embedded, 'vscode');
assert.equal(root.lang, 'zh-CN');
assert.equal(root.dataset.theme, 'dark');
assert.ok(!$('theme').disabled);
assert.equal($('theme').value, 'system');
assert.equal($('theme-auto').textContent, '跟随编辑器');
const host = context.window;
assert.equal(host.parent.ready, 'rmon:ready');
const data = {type: 'rmon:theme', theme: 'light'};
host.message({source: {}, data});
assert.equal(root.dataset.theme, 'dark');
host.message({source: host.parent, data});
assert.equal(root.dataset.theme, 'light');
host.message({source: host.parent, data: {...data, theme: 'dark'}});
assert.equal(root.dataset.theme, 'dark');
const choose = theme => { $('theme').value = theme; $('theme').trigger('change'); };
const logo = $('router-logo');
Object.defineProperty(logo, 'outerHTML', {
  get() { return `<svg data-theme="${this.dataset.theme}" fill="#abc"/>`; },
});
const checkIcon = theme => {
  assert.equal(logo.dataset.theme, theme);
  assert.equal($('favicon').href, 'data:image/svg+xml,' + encodeURIComponent(logo.outerHTML));
};
choose('light');
assert.equal(root.dataset.theme, 'light');
assert.equal(root.dataset.editorTheme, 'dark');
checkIcon('light');
assert.equal(stored['router-monitor-editor-theme'], 'light');
choose('dark');
checkIcon('dark');
host.message({source: host.parent, data});
assert.equal(root.dataset.editorTheme, 'light');
assert.equal(root.dataset.theme, 'dark');
assert.equal(stored['router-monitor-editor-theme'], 'dark');
assert.equal(stored['router-monitor-theme'], 'light');
choose('system');
assert.equal(root.dataset.theme, 'light');
checkIcon('light');
assert.equal(stored['router-monitor-editor-theme'], 'system');
""",
            editor=True,
            dark=False,
            stored={"router-monitor-theme": "light"},
        )

    def test_webview_restores_manual_theme_over_editor_and_system(self):
        self.evaluate(
            """
assert.equal(root.dataset.theme, 'light');
assert.equal($('theme').value, 'light');
assert.equal(root.dataset.editorTheme, 'dark');
media.handler();
assert.equal(root.dataset.theme, 'light');
""",
            editor=True,
            dark=True,
            stored={"router-monitor-editor-theme": "light"},
        )

    def test_preferences_initialize_and_follow_system_theme(self):
        for theme in ["light", "dark", "system"]:
            with self.subTest(theme=theme):
                self.evaluate(
                    f"""
assert.equal(root.lang, 'zh-CN');
assert.equal(root.dataset.theme, {"light" if theme == "light" else "dark"!r});
media.matches = false;
media.handler();
assert.equal(root.dataset.theme, {"dark" if theme == "dark" else "light"!r});
assert.equal($('status').textContent, '实时');
assert.equal($('updated').textContent, '12:00:00');
assert.match($('updated').title, /更新于 12:00:00 · 快照距今 0 秒/);
assert.match($('interval').title, /采集间隔 2 秒/);
assert.deepEqual(Object.keys(context).sort(), initialGlobals);
""",
                    stored={"router-monitor-theme": theme, "router-monitor-language": "zh-CN"},
                    dark=True,
                )
        for blocked in [False, True]:
            self.evaluate(
                "assert.equal(root.lang, 'en'); assert.equal(root.dataset.theme, 'light');",
                stored={"router-monitor-theme": "invalid", "router-monitor-language": "invalid"},
                blocked=blocked,
            )

    def test_keepalive_ignores_late_responses_after_switching_router(self):
        self.evaluate(
            r"""
const open = () => {
  $('settings-toggle').trigger('click');
  return $('show-keepalive-settings').trigger('click');
};
const requests = [];
const fetchDashboard = context.fetch;
context.fetch = (path, options) => {
  if (!path.startsWith('/settings/keepalive')) return fetchDashboard(path, options);
  return new Promise(resolve => {
    requests.push({path, method: options.method, finish: mode => resolve({
      ok: true, json: async () => ({editable: true, supported: true, models: [], settings: {mode, keepalive_models: null}}),
    })});
  });
};
const first = open();
const other = fixture.fleet[1].name;
$('keepalive-router').value = other;
const second = $('keepalive-router').trigger('change');
requests[0].finish('adaptive');
await first;
assert.equal($('keepalive-fields').hidden, true);
assert.equal($('save-keepalive').disabled, true);
assert.equal(requests[1].path, '/settings/keepalive?router=' + encodeURIComponent(other));
requests[1].finish('off');
await second;
assert.equal($('keepalive-mode').value, 'off');
assert.equal($('keepalive-fields').hidden, false);
assert.equal($('save-keepalive').disabled, false);
fixture.fleet = fixture.fleet.filter(target => target.name !== other);
await tick();
assert.equal($('keepalive-router').value, 'first');
assert.equal($('keepalive-settings').hidden, true);
assert.equal($('save-keepalive').disabled, true);
$('keepalive-settings').trigger('submit');
assert.equal(requests.length, 2);
const reload = $('show-keepalive-settings').trigger('click');
assert.equal(requests[2].path, '/settings/keepalive?router=first');
fixture.snapshot.router_url = 'http://replacement:2730';
await tick();
requests[2].finish('off');
await reload;
assert.equal($('save-keepalive').disabled, true);
const retry = $('show-keepalive-settings').trigger('click');
requests[3].finish('off');
await retry;
assert.equal($('save-keepalive').disabled, false);
$('keepalive-router').value = '';
$('keepalive-settings').trigger('submit');
assert.equal(requests.length, 4);
assert.equal($('save-keepalive').disabled, true);
""",
            multiple=True,
        )

    def test_keepalive_rejects_a_replaced_router_before_the_next_poll(self):
        self.evaluate(
            r"""
fixture.keepalive = {
  editable: true, supported: true, models: [], router_url: 'http://before:2730',
  settings: {mode: 'off', keepalive_models: null},
};
$('settings-toggle').trigger('click');
await $('show-keepalive-settings').trigger('click');
const fetchDashboard = context.fetch;
let expected;
context.fetch = (path, options) => {
  if (options.method !== 'PUT') return fetchDashboard(path, options);
  expected = options.headers['X-Router-URL'];
  return {ok: false, status: 409};
};
await $('keepalive-settings').trigger('submit');
assert.equal(decodeURIComponent(expected), fixture.keepalive.router_url);
assert.match($('keepalive-feedback').textContent, /address changed/);
assert.equal($('save-keepalive').disabled, true);
assert.equal($('keepalive-router').disabled, false);
fixture.keepalive.router_url = 'http://after:2730';
await $('show-keepalive-settings').trigger('click');
assert.equal($('save-keepalive').disabled, false);
await $('keepalive-settings').trigger('submit');
assert.equal(decodeURIComponent(expected), fixture.keepalive.router_url);
""",
            multiple=True,
        )

    def test_settings_load_and_apply_keepalive(self):
        self.evaluate(r"""
fixture.keepalive = {editable: true, supported: true, models: ['model-a', 'model-b', 'model-c'], settings: {
  mode: 'adaptive', keepalive_models: ['model-a', 'offline-model'], keepalive_interval: 2, keepalive_max_interval: 60,
  keepalive_traffic_poll_interval: 0.25, keepalive_min_tokens: 0, keepalive_max_tokens: 4096,
  keepalive_concurrency: 48, keepalive_prompt_words: 4096,
}};
assert.equal(fixture.requests.includes('/settings/keepalive'), false);
$('settings-toggle').trigger('click');
assert.equal($('settings').open, true);
assert.equal($('display-settings').hidden, false);
await $('show-keepalive-settings').trigger('click');
assert.equal($('display-settings').hidden, true);
assert.equal($('save-keepalive').disabled, false);
assert.equal($('keepalive-interval-label').textContent, 'Round interval (s)');
assert.equal($('keepalive-traffic-setting').hidden, false);
const scope = $('keepalive-model-scope');
const models = $('keepalive-model-picker');
const model = name => $('keepalive-models').children.find(label => label.children[1].textContent === name).children[0];
const blocksEscape = () => {
  let blocked = false;
  $('settings').trigger('cancel', {preventDefault() { blocked = true; }});
  return blocked;
};
assert.equal(scope.value, 'selected');
assert.equal(models.hidden, false);
assert.deepEqual($('keepalive-models').children.map(label => label.children[1].textContent), ['model-a', 'model-b', 'model-c']);
assert.equal(model('model-a').type, 'checkbox');
assert.equal(model('model-a').checked, true);
assert.equal(blocksEscape(), false);
model('model-c').checked = true;
assert.equal(blocksEscape(), true);
$('keepalive-mode').value = 'unconditional';
$('keepalive-mode').trigger('change');
assert.match($('keepalive-mode-note').textContent, /during inference/);
assert.equal($('keepalive-interval-label').textContent, 'Failure retry interval (s)');
assert.equal($('keepalive-traffic-setting').hidden, true);
const field = id => allElements().find(element => element.dataset.keepalive === id);
assert.equal(field('keepalive_total_concurrency'), undefined);
assert.equal(field('keepalive_traffic_poll_interval').disabled, true);
field('keepalive_traffic_poll_interval').value = '';
field('keepalive_concurrency').value = '128';
await tick();
$('settings').trigger('click');
assert.equal($('settings').open, true);
$('show-display-settings').trigger('click');
await $('show-keepalive-settings').trigger('click');
assert.equal(field('keepalive_concurrency').value, '128');
assert.equal(model('model-a').checked, true);
assert.equal(fixture.requests.filter(path => path === '/settings/keepalive').length, 1);
field('keepalive_min_tokens').value = '5000';
await $('keepalive-settings').trigger('submit');
assert.equal(fixture.keepalive.settings.mode, 'adaptive');
assert.match($('keepalive-feedback').textContent, /Minimum tokens/);
field('keepalive_min_tokens').value = '1024';
await $('keepalive-settings').trigger('submit');
assert.equal(fixture.keepalive.settings.mode, 'unconditional');
assert.deepEqual(fixture.keepalive.settings.keepalive_models, ['model-a', 'model-c']);
assert.equal(fixture.keepalive.settings.keepalive_concurrency, 128);
assert.equal(fixture.keepalive.settings.keepalive_traffic_poll_interval, 0.25);
assert.equal($('keepalive-feedback').textContent, 'Saved for this Router.');
assert.equal($('settings').open, true);
assert.equal(blocksEscape(), false);
for (const name of fixture.keepalive.settings.keepalive_models) model(name).checked = false;
await $('keepalive-settings').trigger('submit');
assert.deepEqual(fixture.keepalive.settings.keepalive_models, []);
scope.value = 'all';
scope.trigger('change');
await $('keepalive-settings').trigger('submit');
assert.equal(fixture.keepalive.settings.keepalive_models, null);
$('settings-close').trigger('click');
assert.equal($('settings').open, false);
assert.equal($('settings-toggle').focused, true);

fixture.keepalive.models = [];
fixture.keepalive.settings.keepalive_models = ['offline-model'];
$('settings-toggle').trigger('click');
await $('show-keepalive-settings').trigger('click');
assert.equal($('keepalive-models').hidden, true);
assert.equal($('keepalive-models-empty').hidden, false);
field('keepalive_concurrency').value = '16';
await $('keepalive-settings').trigger('submit');
assert.equal(fixture.keepalive.settings.keepalive_concurrency, 16);
assert.deepEqual(fixture.keepalive.settings.keepalive_models, ['offline-model']);
""")

    def test_filters_expansion_and_language_changes_preserve_user_state(self):
        self.evaluate(r"""
assert.match($('worker-rows').innerHTML, /healthy:4563/);
assert.match($('worker-rows').innerHTML, /warning:4563/);
assert.doesNotMatch($('worker-rows').innerHTML, /unavailable:4563/);
assert.equal(unavailable().getAttribute('aria-expanded'), 'false');
const groups = $('worker-rows').innerHTML.split('<tr class="worker-model">').slice(1);
assert.equal(groups.length, 2);
assert.match(groups[0], />a<\/span>[\s\S]*>1\/1<\/span>/);
assert.match(groups[0], /healthy:4563/);
assert.doesNotMatch(groups[0], /warning:4563/);
assert.match(groups[1], />b<\/span>[\s\S]*>0\/2<\/span>/);
assert.match(groups[1], /warning:4563/);
// Registry-only models can have workers without a corresponding chart series.
delete fixture.snapshot.by_model_stats.a;
fixture.snapshot.worker_rows.push({...fixture.snapshot.worker_rows[0], url: 'http://another:4563'});
await tick();
const modelA = () => $('worker-rows').innerHTML.split('<tr class="worker-model">')[1];
assert.match(modelA(), />a<\/span>[\s\S]*>2\/2<\/span>/);
assert.ok(modelA().indexOf('another:4563') < modelA().indexOf('healthy:4563'));
allElements().find(element => element.dataset.key === 'url').trigger('click');
assert.ok(modelA().indexOf('healthy:4563') < modelA().indexOf('another:4563'));
assert.doesNotMatch(modelA(), /warning:4563/);
unavailable().focus();
unavailable().trigger('click');
assert.equal(document.activeElement, unavailable());
assert.match($('worker-rows').innerHTML, />b<\/td>/);
assert.match($('worker-rows').innerHTML, /unavailable:4563/);
workerButton('http://warning:4563').focus();
workerButton('http://warning:4563').trigger('click');
await tick();
assert.equal(document.activeElement, workerButton('http://warning:4563'));
assert.match($('worker-rows').innerHTML, /Request success 70%/);
choice('model', 'b').trigger('click');
$('language').value = 'zh-CN'; $('language').trigger('change');
assert.equal($('clear-model').textContent, 'b');
assert.equal($('worker-rows').innerHTML.split('<tr class="worker-model">').length, 2);
assert.match($('worker-rows').innerHTML, />b<\/span>[\s\S]*>0\/2<\/span>/);
assert.doesNotMatch($('worker-rows').innerHTML, />总计<|>Worker 数</);
assert.equal($('status').textContent, '实时');
assert.equal(unavailable().getAttribute('aria-expanded'), 'true');
assert.match($('worker-rows').innerHTML, /请求成功率 70%/);
assert.doesNotMatch($('worker-rows').innerHTML, /healthy:4563/);
assert.equal(stored['router-monitor-language'], 'zh-CN');
$('theme').value = 'light'; $('theme').trigger('change');
assert.equal(root.dataset.theme, 'light');
assert.equal(stored['router-monitor-theme'], 'light');
$('search').value = 'router:2730'; $('search').trigger('input');
assert.match($('worker-rows').innerHTML, /无匹配项/);
assert.equal(unavailable(), undefined);
""")

    def test_collapsed_model_keeps_live_totals_and_independent_worker_state(self):
        self.evaluate(r"""
const toggle = model => allElements().find(e => e.dataset.modelToggle === model);
const html = () => $('worker-rows').innerHTML;
fixture.snapshot.worker_rows[1].queue_latency_s = 1.25;
fixture.snapshot.worker_rows[1].counter_window.retract_delta = 3;
fixture.snapshot.worker_rows[2].queue_latency_s = 2.5;
fixture.snapshot.worker_rows[2].counter_window = {retract_delta: 4};
await tick();
workerButton('http://warning:4563').trigger('click');
unavailable().trigger('click');
toggle('b').trigger('click');
assert.equal(toggle('b').getAttribute('aria-expanded'), 'false');
assert.equal(toggle('a').getAttribute('aria-expanded'), 'true');
assert.match(html(), /healthy:4563/);
assert.doesNotMatch(html(), /warning:4563|Request success/);
assert.doesNotMatch($('worker-rows').innerHTML, /unavailable:4563/);
assert.match(html(), />1,000<\/td>/);
assert.match(html(), />2.5<\/td>/);
assert.match(html(), />7<\/td>/);
assert.deepEqual(JSON.parse(stored['router-monitor-collapsed:']), ['b']);
fixture.snapshot.by_model_stats.b.tps = 2400;
fixture.snapshot.by_model_stats.b.coverage = {waiting: 1, gen_tps: 2};
fixture.snapshot.by_model_stats.b.waiting = 0;
delete fixture.snapshot.worker_rows[2].counter_window;
await tick();
assert.match(html(), /title="1\/2 observed">0<\/span>/);
assert.match(html(), /title="1\/2 observed">3<\/span>/);
assert.match(html(), />2,400<\/td>/);
assert.doesNotMatch(html(), /warning:4563/);
$('search').value = 'warning'; $('search').trigger('input');
assert.match(html(), />0\/2<\/span>/);
assert.match(html(), />2,400<\/td>/);
assert.doesNotMatch(html(), /healthy:4563/);
assert.match(html(), /Request success 70%/);
workerButton('http://warning:4563').trigger('click');
assert.doesNotMatch(html(), /Request success 70%/);
toggle('b').trigger('click');
await tick();
assert.doesNotMatch(html(), /warning:4563/);
$('search').value = 'unavailable'; $('search').trigger('input');
assert.match(html(), /unavailable:4563/);
assert.equal(toggle('b').getAttribute('aria-expanded'), 'true');
$('search').value = ''; $('search').trigger('input');
assert.equal(toggle('b').getAttribute('aria-expanded'), 'false');
assert.deepEqual(JSON.parse(stored['router-monitor-collapsed:']), ['b']);
toggle('b').trigger('click');
assert.match(html(), /Request success 70%/);
""")

    def test_restored_model_and_trend_preferences(self):
        self.evaluate(
            r"""
assert.doesNotMatch($('worker-rows').innerHTML, /healthy:4563/);
assert.match($('worker-rows').innerHTML, /warning:4563/);
const order = [...$('trends').innerHTML.matchAll(/data-chart="([^"]+)"/g)].map(m => m[1]);
assert.equal(order[0], 'running');
assert.equal(new Set(order).size, renderedCharts.size);
assert.equal(order.length, renderedCharts.size);
assert.ok(!order.includes('gone') && !order.includes('abort'));
const grid = $('trends');
grid.children = order.map(chart => new Element({'data-chart': chart}));
grid.style = {setProperty(key, value) { this[key] = value; }};
grid.clientWidth = 900;
const resize = {dataset: {action: 'resize'}, closest: () => resize};
grid.trigger('keydown', {target: resize, key: 'ArrowLeft'});
assert.equal(grid.style['--columns'], 2);
assert.deepEqual(JSON.parse(stored['router-monitor-trends']), {width: 444, order});
""",
            stored={
                "router-monitor-collapsed:": '["a"]',
                "router-monitor-trends": '{"order":["abort","running","gone","running"],"width":360}',
            },
        )

    def test_worker_badges_explain_health_in_both_languages(self):
        self.evaluate(r"""
const worker = fixture.snapshot.worker_rows[1];
for (const [ranks, level, english, chinese] of [
  [7, 0, 'Rank unhealthy', 'rank 不健康'],
  [8, 1, 'Slow compute', '计算慢'],
  [8, 89, 'Slow compute', '计算慢'],
  [8, 90, 'healthy', '健康'],
  [8, 99.9, 'healthy', '健康'],
  [8, 100, 'Suspected stall', '疑似卡住'],
  [7, 91, 'Rank unhealthy', 'rank 不健康'],
  [8, null, 'healthy', '健康'],
]) {
  worker.healthy_ranks = ranks;
  worker.health_level = level;
  worker.slow_compute = level > 0 && level < 90;
  worker.status = ranks === 8 && !worker.slow_compute && level < 100 ? 'healthy' : 'unhealthy';
  await tick();
  for (const [language, label] of [['en', english], ['zh-CN', chinese]]) {
    $('language').value = language; $('language').trigger('change');
    assert.ok($('worker-rows').innerHTML.includes('>' + label + '</span>'), label);
    const title = language === 'en' ? 'Healthy ranks' : '健康 rank';
    const html = $('worker-rows').innerHTML;
    assert.ok(html.includes('>' + title + '</span><b>' + ranks + '/8</b>'));
    assert.equal(html.includes('>' + ranks + '/8</span>'), ranks < 8);
  }
}
Object.assign(worker, {status: 'unhealthy', slow_compute: true, registry_failed: false,
  healthy_ranks: 7, unhealthy_ranks: 0});
await tick();
assert.match($('worker-rows').innerHTML, /计算慢/);
assert.doesNotMatch($('worker-rows').innerHTML, /rank 不健康|异常 Rank/);
unavailable().trigger('click');
assert.match($('worker-rows').innerHTML, /rank 不健康/);
""")

    def test_health_tooltip_reports_coverage_without_abort_metrics(self):
        self.evaluate(r"""
const html = () => $('worker-rows').innerHTML;
const [one, two] = fixture.snapshot.worker_rows;
one.counter_window = {abort_delta: 1};
two.counter_window = {abort_delta: 2};
fixture.snapshot.worker_rows[2].model = 'offline';
Object.assign(fixture.snapshot.by_model_stats.a, {ranks: 8, healthy_ranks: 8, metrics_workers: 1});
await tick();
assert.match(html(), /tabindex="0" data-health-key="[^"]+" aria-describedby="[^"]+"/);
assert.match(html(), /role="tooltip" hidden>.*Healthy workers<\/span><b>1\/1<\/b>/);
assert.match(html(), /Reporting metrics<\/span><b>1\/1<\/b>/);
assert.match(html(), /Healthy ranks<\/span><b>0\/8<\/b><span>Reporting metrics<\/span><b>0\/1<\/b>/);
assert.doesNotMatch(html(), /abort|request-warning/i);
assert.ok(!renderedCharts.has('plot-abort'));
$('language').value = 'zh-CN'; $('language').trigger('change');
assert.match(html(), /健康 rank<\/span><b>8\/8<\/b>/);
assert.match(html(), /指标上报<\/span><b>1\/1<\/b>/);
assert.doesNotMatch(html(), /中止|abort/i);
""")

    def test_worker_filters_follow_available_choices_and_preserve_focus_on_poll(self):
        self.evaluate(r"""
assert.equal($('filter-trigger').hidden, false);
assert.deepEqual(choices('health').map(e => e.dataset.value), ['healthy', 'unhealthy']);
choice('model', 'b').trigger('click');
const before = choice('model', 'b');
before.focus();
await tick();
assert.equal(choice('model', 'b'), before);
assert.equal(before.getAttribute('aria-pressed'), 'true');
// An unrelated change in health choices must not lose the focused model.
fixture.snapshot.worker_rows[1].status = 'unknown';
await tick();
assert.equal(document.activeElement, choice('model', 'b'));
fixture.snapshot.worker_rows[1].status = 'unhealthy';
await tick();
$('language').value = 'zh-CN'; $('language').trigger('change');
assert.equal($('clear-model').textContent, 'b');
assert.equal($('clear-model').getAttribute('aria-label'), '移除筛选条件「b」');
assert.match($('worker-filters').innerHTML, /异常/);
choice('health', 'healthy').trigger('click');
assert.match($('worker-rows').innerHTML, /无匹配项/);
assert.equal($('clear-health').hidden, false);
$('clear-model').trigger('click');
assert.match($('worker-rows').innerHTML, /healthy:4563/);
choice('health', 'healthy').trigger('click');
assert.equal($('clear-health').hidden, true);
assert.match($('worker-rows').innerHTML, /warning:4563/);
choice('model', 'b').trigger('click');
choice('health', 'unhealthy').trigger('click');
// Both selected values are now the only choices. Neither may remain a hidden filter.
const [first, second, third] = fixture.snapshot.worker_rows;
fixture.snapshot.worker_rows = [second, third];
await tick();
assert.equal($('filter-trigger').hidden, true);
assert.equal(document.activeElement, $('search'));
assert.equal($('clear-model').hidden, true);
assert.equal($('clear-health').hidden, true);
assert.equal($('worker-filters').innerHTML, '');
fixture.snapshot.worker_rows.push(first);
await tick();
assert.match($('worker-rows').innerHTML, /healthy:4563/);
assert.equal(unavailable().getAttribute('aria-expanded'), 'false');
""")

    def test_worker_filters_show_only_meaningful_groups(self):
        self.evaluate(r"""
const [a, b] = fixture.snapshot.worker_rows;
fixture.snapshot.worker_rows = [a, b];
b.model = a.model;
b.status = 'unknown';
await tick();
assert.equal(choices('model').length, 0);
assert.equal($('filter-trigger').hidden, false);
choice('health', 'unknown').trigger('click');
assert.match($('worker-rows').innerHTML, /warning:4563/);
assert.doesNotMatch($('worker-rows').innerHTML, /healthy:4563/);
b.status = 'healthy';
b.model = 'a <other>';
await tick();
assert.equal($('clear-health').hidden, true);
assert.equal(choices('health').length, 0);
assert.match($('worker-filters').innerHTML, /a &lt;other&gt;/);
choice('model', 'a').trigger('click');
assert.doesNotMatch($('worker-rows').innerHTML, /warning:4563/);
fixture.snapshot.worker_rows = [b];
await tick();
assert.equal($('filter-trigger').hidden, true);
assert.match($('worker-rows').innerHTML, /warning:4563/);
fixture.snapshot.worker_rows = [];
await tick();
assert.equal($('filter-trigger').hidden, true);
""")

    def test_single_model_router_keeps_independent_model_row_and_diagnostics(self):
        self.evaluate(
            r"""
const html = () => $('worker-rows').innerHTML;
const worker = fixture.snapshot.worker_rows[0];
fixture.snapshot.worker_rows = [worker];
Object.assign(worker, {model: 'model <one>', hit_pct: 0, hit_ranks: [0, null, 96.3],
  dp_metrics: [{rank: '2', batch_hit_pct: 96.3}]});
Object.assign(fixture.snapshot.summary, {metrics_workers: 3, healthy_ranks: 24, health_missing_workers: 0});
fixture.fleet = [fixture.fleet[0], fixture.fleet[2]];
await tick();
const modelToggle = () => allElements().find(e => e.dataset.modelToggle === encodeURIComponent(worker.model));
const routerToggle = () => allElements().find(e => e.dataset.routerToggle === 'first');
assert.doesNotMatch(html().split('</tr>')[0], /model &lt;one&gt;/);
assert.match(html(), /class="worker-model"[\s\S]*>model &lt;one&gt;<\/span>/);
assert.equal(modelToggle().getAttribute('aria-expanded'), 'true');
modelToggle().trigger('click');
await tick();
assert.equal(routerToggle().getAttribute('aria-expanded'), 'true');
assert.equal(modelToggle().getAttribute('aria-expanded'), 'false');
assert.ok(!workerButton(worker.url));
modelToggle().trigger('click');
assert.match(html(), /title="DP · 0 \/ — \/ 96.3%">0<\/span>/);
assert.equal($('prefill-header').hidden, true);
assert.doesNotMatch($('balance').innerHTML, /Metrics|healthy ranks/);
assert.match($('workers-title').title, /Metrics 3\/3 · 24\/24 healthy ranks/);
workerButton(worker.url).trigger('click');
assert.match(html(), /colspan="11"/);
assert.match(html(), />96.3<\/td>/);
worker.hit_pct = null;
worker.prefill_tokens = 0;
await tick();
assert.match(html(), />DP 0–96<\/span>/);
delete worker.hit_ranks;
await tick();
assert.match(html(), />DP 96<\/span>/);
assert.equal($('prefill-header').hidden, false);
assert.match(html(), /colspan="12"/);
$('window').value = '600'; await $('window').trigger('change');
assert.equal($('history-note').textContent, 'Last 10 h');
""",
            multiple=True,
            selected="first",
        )

    def test_gateway_identity_deployments_and_unknown_rank_health(self):
        self.evaluate(r"""
fixture.snapshot.router_type = 'litellm';
fixture.snapshot.router_label = 'LiteLLM';
fixture.snapshot.registry_scope = 'deployments';
fixture.snapshot.rps = 12.5;
const worker = fixture.snapshot.worker_rows[1];
worker.ranks = null;
worker.healthy_ranks = null;
worker.registry_failed = true;
worker.health_level = null;
worker.success_pct = 100;
await tick();
assert.match($('router-kind').textContent, /LiteLLM/);
assert.match($('endpoint').textContent, /12.5 req\/s/);
assert.equal($('workers-title').textContent, 'Deployment fleet');
assert.match($('worker-rows').innerHTML, /Upstream unhealthy/);
workerButton('http://warning:4563').trigger('click');
assert.match($('worker-rows').innerHTML, />Rank health unreported</);
assert.doesNotMatch($('worker-rows').innerHTML, /\{healthy\}|\{total\}/);
$('language').value = 'zh-CN'; $('language').trigger('change');
assert.equal($('workers-title').textContent, '模型部署');
assert.match($('worker-rows').innerHTML, /上游不健康/);
assert.match($('worker-rows').innerHTML, />未提供 rank 健康状态</);
""")

    def test_polling_renders_trends_and_retains_data_during_connection_failure(self):
        self.evaluate(
            r"""
assert.equal(Number($('window').value), 5);
assert.equal($('history-note').textContent, 'Last 5 min');
assert.equal($('status').textContent, 'Live');
assert.ok($('settings'));
for (const removed of ['pause', 'refresh', 'download', 'models', 'age']) assert.equal($(removed), undefined);
$('interval').value = '3.5'; await $('interval').trigger('change');
assert.ok([...timers.values()].some(timer => timer.delay === 3500));
assert.equal(stored['router-monitor-interval'], '3.5');
$('interval').value = ''; await $('interval').trigger('input');
assert.ok([...timers.values()].some(timer => timer.delay === 3500));
$('interval').value = '3.5';

$('window').value = '10';
const pending = $('window').trigger('input');
$('window').value = '120.5';
$('window').trigger('input');
$('window').trigger('change');
await pending;
await flush();
assert.equal(fixture.requests.at(-1), '/history?n=3615');
assert.equal($('history-note').textContent, 'Last 120.5 min');
for (const chart of renderedCharts.values()) {
  const yAxis = chart.getOption().yAxis?.[0];
  assert.equal(yAxis.scale, true);
  assert.equal(yAxis.min({min: 0, max: 1}), 0);
  assert.ok(yAxis.max({min: 0, max: 0}) >= 1);
  const axis = chart.getOption().xAxis?.[0];
  if (axis?.type === 'time') {
    assert.ok(axis.max - axis.min <= 120.5 * 60000);
    assert.equal(axis.min, fixture.history[0].at * 1000);
  }
}
assert.equal($('history-note').textContent, 'Last 120.5 min');
const percentageAxis = renderedCharts.get('plot-success').getOption().yAxis[0];
assert.equal(percentageAxis.max({min: 99, max: 100}), 100);
const countAxis = renderedCharts.get('plot-running').getOption().yAxis[0];
assert.equal(countAxis.minInterval, 1);
assert.ok(Number.isInteger(countAxis.max({min: 0, max: 3})));

assert.equal($('history-note').title, '2 samples');
const plots = [...elements].filter(([id]) => id.startsWith('plot-'));
for (const [, plot] of plots) {
  assert.match(plot.innerHTML, /<svg/);
  assert.doesNotMatch(plot.innerHTML, /NaN/);
}
fixture.snapshot.prom_ok = false;
await tick();
assert.equal($('notice').hidden, false);
$('dismiss-notice').trigger('click');
assert.equal($('notice').hidden, true);
await tick();
assert.equal($('notice').hidden, true);
assert.equal($('status').textContent, 'Missing data');
$('language').value = 'zh-CN'; $('language').trigger('change');
assert.equal($('dismiss-notice').attrs['aria-label'], '关闭提示');
assert.equal($('notice').hidden, true);
$('language').value = 'en'; $('language').trigger('change');
fixture.snapshot.prom_ok = true;
await tick();
assert.equal($('status').textContent, 'Live');
assert.equal($('notice').hidden, true);
fixture.snapshot.prom_ok = false;
await tick();
assert.equal($('notice').hidden, false);
fixture.snapshot.prom_ok = true;
fixture.failed = 'history';
await tick();
assert.equal($('status').textContent, 'Live');
assert.equal($('notice').hidden, true);
assert.equal($('history-warning').textContent, 'History unavailable');
assert.equal($('history-warning').hidden, false);
fixture.failed = 'all';
await tick();
assert.equal($('status').textContent, 'Disconnected');
assert.equal($('notice-text').textContent, 'Monitor unreachable');
$('dismiss-notice').trigger('click');
await tick(3000);
assert.equal($('notice').hidden, true);
assert.equal($('history-note').title, '2 samples');
assert.match($('worker-rows').innerHTML, /warning:4563/);
fixture.failed = null;
await tick(3000);
assert.equal($('history-warning').hidden, true);
assert.equal($('status').textContent, 'Live');
assert.equal($('notice').hidden, true);
choice('health', 'unhealthy').trigger('click');
assert.equal(unavailable().getAttribute('aria-expanded'), 'true');
assert.match($('worker-rows').innerHTML, /warning:4563/);
await tick();
assert.deepEqual(fixture.requests.slice(-2), ['/data', '/history?n=3615']);
assert.equal($('status').textContent, 'Live');
""",
            stored={"router-monitor-window": "180"},
        )

    def test_slow_history_does_not_delay_live_updates_or_overwrite_a_replaced_router(self):
        self.evaluate(
            r"""
const original = context.fetch;
let resolveHistory;
let batches = 0;
context.fetch = async (path, options) => {
  if (path.startsWith('/history')) {
    batches++;
    if (batches === 1) return new Promise(resolve => {resolveHistory = resolve;});
  }
  return original(path, options);
};
fixture.fleet = [fixture.fleet[0]];
fixture.snapshot.router_url = 'http://replacement';
await tick();
assert.equal(batches, 1);
fixture.snapshot.summary.tps = 5000;
fixture.snapshot.router_url = 'http://newest';
fixture.snapshot.ts = '2026-10-25 12:00:04';
await tick();
assert.match($('cards').innerHTML, />5K /);
assert.equal($('updated').textContent, '12:00:04');
assert.match($('endpoint').textContent, /^1 router\b/);
await tick();
assert.equal(batches, 1);
resolveHistory({ok: true, json: async () => []});
await flush();
assert.equal(batches, 2);
assert.equal($('history-note').title, '2 samples');
assert.equal($('history-warning').hidden, true);
""",
            multiple=True,
        )

    def test_single_router_discards_history_from_replaced_endpoint(self):
        self.evaluate(r"""
const original = context.fetch;
let resolveHistory;
context.fetch = (path, options) => {
  if (path.startsWith('/history') && !resolveHistory)
    return new Promise(resolve => {resolveHistory = resolve;});
  return original(path, options);
};
await tick();
fixture.snapshot.router_url = 'http://replacement';
fixture.snapshot.by_model_stats = {newModel: {running: 5}};
fixture.snapshot.collected_at = fixture.history.at(-1).at + 2;
fixture.failed = 'history';
await tick();
assert.equal($('history-note').title, '0 samples');
resolveHistory({ok: true, json: async () => fixture.history});
await flush();
assert.equal($('history-warning').hidden, false);
const series = renderedCharts.get('plot-running').getOption().series.filter(Boolean);
assert.equal(series.length, 1);
assert.equal(series[0].id, 'newModel');
""")

    def test_history_requests_leave_room_for_live_traffic(self):
        self.evaluate(
            r"""
const original = context.fetch;
let active = 0, peak = 0, total = 0;
context.fetch = async (path, options) => {
  if (path.startsWith('/history')) {
    total++;
    peak = Math.max(peak, ++active);
    await Promise.resolve();
    active--;
  }
  return original(path, options);
};
fixture.fleet = Array.from({length: 8}, (_, i) => ({...fixture.fleet[0], name: 'router-' + i}));
await tick();
assert.equal(total, 8);
assert.equal(peak, 4);
assert.equal($('history-warning').hidden, true);
""",
            multiple=True,
        )

    def test_resume_replaces_suspended_request_and_ignores_late_response(self):
        self.evaluate(
            r"""
const original = context.fetch;
let finish, signal;
context.fetch = (path, options) => {
  if (path !== '/data' || finish) return original(path, options);
  signal = options.signal;
  return new Promise(resolve => {finish = resolve;});
};
const old = tick();
document.hidden = true;
document.visibilitychange();
assert.equal(signal.aborted, false);
document.hidden = false;
fixture.snapshot.ts = '2026-10-25 12:01:23';
await document.visibilitychange();
assert.equal(signal.aborted, true);
assert.equal($('updated').textContent, '12:01:23');
finish({ok: true, json: async () => ({ts: '2026-10-25 12:00:01'})});
await old;
assert.equal($('updated').textContent, '12:01:23');
assert.equal([...timers.values()].filter(t => t.delay === 2000).length, 1);
""",
        )

    def test_single_router_expires_totals_even_when_live_requests_fail(self):
        self.evaluate(r"""
Object.assign(fixture.snapshot.summary, {registered_ranks: 16, ranks: 48});
await tick();
assert.match($('balance').innerHTML, /Service issues · 2/);
assert.match($('balance').innerHTML, /32 ranks missing/);
fixture.failed = 'all';
await tick();
now += 12000;
intervals.find(timer => timer.delay === 1000).callback();
assert.equal($('status').textContent, 'Disconnected');
assert.doesNotMatch($('balance').innerHTML, /Service issues/);
assert.doesNotMatch($('cards').innerHTML, /1.5K/);
fixture.failed = null;
await tick();
assert.match($('balance').innerHTML, /Service issues · 2/);
""")

    def test_unverified_router_does_not_report_a_registry_outage(self):
        self.evaluate(
            r"""
const html = () => $('worker-rows').innerHTML;
const first = fixture.fleet[0];
first.previous = {...first.snapshot, age_seconds: 6};
first.snapshot = {ts: '2026-10-25 12:01:23', age_seconds: 1, registry_ok: false,
  summary: {deployment_state: 'unverified'}, worker_rows: []};
await tick();
assert.match(html(), /class="pill warn">Status unverified</);
assert.doesNotMatch(html(), /Previous sample/);
assert.match($('cards').innerHTML, />1\.5K /);
assert.match(html(), /Worker health is unknown/);
assert.doesNotMatch(html(), /Registry unavailable/);
$('language').value = 'zh-CN'; $('language').trigger('change');
assert.match(html(), /状态校验失败/);
assert.match(html(), /Worker 健康未知/);
assert.match(html(), /采样时间<\/span><b>12:01:23/);
assert.doesNotMatch(html(), /注册表不可用/);
assert.match($('endpoint').textContent, /1\/3/);
first.previous = {ts: first.previous.ts, age_seconds: 35};
first.snapshot.summary.deployment_state = 'retrying';
await tick();
assert.match(html(), /class="pill warn">正在重试</);
assert.doesNotMatch(html(), /状态校验失败|注册表不可用|快照已过期/);
delete first.previous;
delete first.snapshot.summary.deployment_state;
await tick();
assert.match(html(), /注册表不可用/);
first.snapshot = fixture.snapshot;
await tick();
assert.doesNotMatch(html(), /状态校验失败|注册表不可用|正在重试/);
""",
            multiple=True,
            selected="first",
        )

    def test_retrying_rechecks_new_router_failures_once_and_respects_manual_refresh(self):
        self.evaluate(
            r"""
const [first, second] = fixture.fleet;
for (const router of fixture.fleet) router.interval = 10;
const retrying = {ts: '2026-10-25 12:01:23', age_seconds: 1, registry_ok: false,
  summary: {deployment_state: 'retrying'}, worker_rows: []};
first.previous = {...first.snapshot, age_seconds: 3};
first.snapshot = retrying;
await tick();
assert.equal(Number($('interval').value), 10);
assert.match($('worker-rows').innerHTML, /Retrying/);
assert.doesNotMatch($('worker-rows').innerHTML, /Previous sample/);
await tick(1000);
// The first outage persists, but the second Router has just lost its sample.
second.snapshot = retrying;
await tick(10000);
second.snapshot = fixture.snapshot;
await tick(1000);
first.snapshot = fixture.snapshot;
await tick(10000);
assert.doesNotMatch($('worker-rows').innerHTML, /Retrying/);
first.snapshot = retrying;
await tick();
first.snapshot = fixture.snapshot;
second.snapshot = retrying;
await tick(1000);
// Alternating failures must not chain fast polls.
second.snapshot = fixture.snapshot;
await tick(10000);
$('interval').value = '15';
first.snapshot = retrying;
await $('interval').trigger('change');
await tick(15000);
""",
            multiple=True,
        )

    def test_single_router_notice_and_empty_table_agree_on_missing_data(self):
        self.evaluate(r"""
fixture.snapshot = {ts: '2026-10-25 12:01:23', age_seconds: 1, registry_ok: false,
  summary: {deployment_state: 'unverified'}, worker_rows: []};
await tick();
assert.equal($('notice-text').textContent, 'Status unverified');
assert.match($('worker-rows').innerHTML, /Worker health is unknown/);
delete fixture.snapshot.summary.deployment_state;
await tick();
assert.equal($('notice-text').textContent, 'Registry unavailable');
assert.match($('worker-rows').innerHTML, /Registry unavailable/);
""")

    def test_fleet_distinguishes_late_refresh_missing_observations_and_service_failures(self):
        self.evaluate(
            r"""
fixture.fleet = [fixture.fleet[0]];
const s = fixture.snapshot.summary;
Object.assign(s, {workers: 6, healthy_workers: 2, unknown_workers: 4, unhealthy_workers: 0,
  registered_ranks: 16, ranks: 48, healthy_ranks: 16, health_missing_workers: 0});
fixture.snapshot.prom_ok = false;
await tick();
assert.equal($('status').textContent, '采集缺失');
assert.match($('worker-rows').innerHTML, /缺测 32 Rank/);
assert.match($('endpoint').textContent, /^1 个 Router/);
assert.match($('worker-rows').innerHTML, /健康 rank<\/span><b>16\/16<\/b>/);
assert.match($('balance').innerHTML, /缺测 · 4/);
assert.doesNotMatch($('balance').innerHTML, /16\/48/);
assert.doesNotMatch($('balance').innerHTML, /服务异常/);
assert.doesNotMatch($('worker-rows').innerHTML, /异常 Rank/);
Object.assign(s, {unhealthy_workers: 1, healthy_workers: 1, healthy_ranks: 13, unhealthy_ranks: 2});
await tick();
assert.match($('balance').innerHTML, /pill bad">服务异常 · 1/);
assert.match($('worker-rows').innerHTML, /异常 Rank<\/span><b>2<\/b>/);
assert.match($('worker-rows').innerHTML, /缺测 32 Rank/);
now += 36000;
intervals.find(timer => timer.delay === 1000).callback();
assert.equal($('status').textContent, '刷新延迟');
assert.match($('notice-text').textContent, /36 秒/);
assert.doesNotMatch($('balance').innerHTML, /服务异常/);
assert.doesNotMatch($('endpoint').textContent, /0\/1/);
assert.match($('worker-rows').innerHTML, /上次采样/);
fixture.snapshot.age_seconds = 36;
await document.visibilitychange();
assert.equal($('status').textContent, '采集超时');
fixture.snapshot.age_seconds = 0;
fixture.snapshot.prom_ok = true;
Object.assign(s, {unknown_workers: 0, registered_ranks: 48, healthy_ranks: 48, unhealthy_ranks: 0,
  unhealthy_workers: 0, healthy_workers: 6, metrics_workers: 6});
await document.visibilitychange();
assert.equal($('status').textContent, '实时');
assert.equal($('notice').hidden, true);
assert.doesNotMatch($('worker-rows').innerHTML, /缺测 32 Rank/);
fixture.fleet[0].previous = {ts: '2026-10-25 12:00:00', age_seconds: 60};
fixture.fleet[0].snapshot = {ts: '2026-10-25 12:01:00', age_seconds: 0, registry_ok: false};
await tick();
assert.equal($('updated').textContent, '12:00:00');
assert.equal($('status').textContent, '采集缺失');
assert.doesNotMatch($('worker-rows').innerHTML, /上次采样 12:01:00/);
assert.match($('worker-rows').innerHTML, /快照已过期/);
// A failure with no usable previous observation must itself become stale.
fixture.fleet[0].previous = {...fixture.snapshot, age_seconds: null};
await tick();
assert.equal($('status').textContent, '采集缺失');
assert.doesNotMatch($('worker-rows').innerHTML, /上次采样|healthy:4563/);
now += 31000;
intervals.find(timer => timer.delay === 1000).callback();
assert.equal($('status').textContent, '刷新延迟');
assert.match($('worker-rows').innerHTML, /快照已过期/);
delete fixture.fleet[0].previous;
fixture.fleet[0].snapshot.age_seconds = 36;
await tick();
assert.equal($('status').textContent, '采集超时');
assert.match($('worker-rows').innerHTML, /快照已过期/);
""",
            multiple=True,
            stored={"router-monitor-language": "zh-CN"},
        )

    def test_router_tree_isolates_identical_workers_and_keeps_live_totals(self):
        self.evaluate(
            r"""
const other = 'second & "quoted"';
const html = () => $('worker-rows').innerHTML;
const toggle = name => allElements().find(e => e.dataset.routerToggle === encodeURIComponent(name));
const scoped = (name, key, value) => allElements().find(e =>
  e.dataset.scope === encodeURIComponent(name) && e.dataset[key] === encodeURIComponent(value));
assert.deepEqual(fixture.requests, ['/fleet', '/history?n=150&router=first',
  '/history?n=60&router=' + encodeURIComponent(other), '/history?n=300&router=cold']);
assert.equal(html().match(/<code class="router-address">router:2730<\/code>/g).length, 2);
fixture.fleet[1].snapshot.router_url = 'https://[2001:db8::1]/proxy';
await tick();
assert.match(html(), /<code class="router-address">\[2001:db8::1\]:443<\/code>/);
$('search').value = '[2001:db8::1]:443'; $('search').trigger('input');
assert.doesNotMatch(html(), />first<|>cold</);
$('search').value = ''; $('search').trigger('input');
assert.equal(html().match(/class="worker-router"/g).length, 3);
assert.match(html(), /second &amp; &quot;quoted&quot;/);
assert.doesNotMatch(html(), /class="worker-model"/);
assert.match(html(), /Connecting/);
assert.deepEqual(choices('model').map(e => e.dataset.value), ['a', 'b']);
const otherData = fixture.fleet[1].snapshot;
otherData.summary.tps = 2305;
otherData.worker_rows[0].queue_latency_s = 3.5;
otherData.worker_rows[1].counter_window.retract_delta = 42;
await tick();
assert.match(html(), /title="2\/3 observed">2,305<\/span>/);
assert.match(html(), />3.5<\/span>/);
assert.match(html(), />42<\/span>/);
const tps = allElements().find(e => e.dataset.key === 'gen_tps');
tps.trigger('click');
const order = () => allElements().filter(e => e.dataset.routerToggle).map(e => decodeURIComponent(e.dataset.routerToggle));
assert.deepEqual(order(), ['first', other, 'cold']);
tps.trigger('click');
assert.deepEqual(order(), [other, 'first', 'cold']);
toggle('first').trigger('click');
toggle(other).focus();
toggle(other).trigger('click');
assert.equal(document.activeElement, toggle(other));
assert.equal(html().match(/class="worker-model"/g).length, 4);
scoped(other, 'worker', 'http://warning:4563').trigger('click');
unavailable(other).trigger('click');
scoped(other, 'modelToggle', 'a').trigger('click');
assert.equal(scoped('first', 'modelToggle', 'a').getAttribute('aria-expanded'), 'true');
assert.equal(unavailable('first').getAttribute('aria-expanded'), 'false');
assert.deepEqual(JSON.parse(stored['router-monitor-collapsed:router=' + encodeURIComponent(other)]), ['a']);
await tick();
assert.equal(html().match(/Request success 70%/g).length, 1);
assert.equal(html().match(/unavailable:4563/g).length, 1);
toggle(other).trigger('click');
assert.doesNotMatch(html(), /Request success|unavailable:4563/);
$('search').value = 'second'; $('search').trigger('input');
assert.doesNotMatch(html(), />first<|>cold</);
assert.match(html(), /Request success/);
$('search').value = ''; $('search').trigger('input');
assert.equal(toggle(other).getAttribute('aria-expanded'), 'false');
choice('health', 'healthy').trigger('click');
assert.match(html(), /title="2\/3 observed">2,305<\/span>/);
assert.doesNotMatch(html(), /warning:4563|>cold</);
$('clear-health').trigger('click');
fixture.fleet[2].snapshot = {ts: '2026-10-25 12:00:01', registry_ok: false};
await tick();
assert.match(html(), /Registry unavailable/);
assert.match(html(), /healthy:4563/);
""",
            multiple=True,
        )

    def test_fleet_overview_combines_live_observations_independently_of_the_open_router(self):
        self.evaluate(
            r"""
const second = fixture.fleet[1].snapshot;
const toggle = name => allElements().find(e => e.dataset.routerToggle === encodeURIComponent(name));
const cards = () => [...$('cards').innerHTML.matchAll(/class="value">([^<]+)/g)].map(m => m[1].trim());
const name = fixture.fleet[1].name;
assert.equal(toggle(name).getAttribute('aria-expanded'), 'true');
assert.equal(toggle('first').getAttribute('aria-expanded'), 'false');
assert.doesNotMatch($('worker-rows').innerHTML, /data-overview|aria-current|router-overview/);
assert.equal(Number($('interval').value), 1);
fixture.snapshot.rps = 3;
fixture.snapshot.age_seconds = 1;
fixture.snapshot.registry_scope = second.registry_scope = 'deployments';
second.rps = 7;
Object.assign(second.summary, {tps: 2500, running: 9, waiting: 4, kv_pct: 78, healthy_workers: 2});
for (const [s, cached, prompt, ttft, n, running] of [
  [fixture.snapshot, 1, 10, 10, 1, [0, 1, 2]],
  [second, 81, 90, 50, 3, [1, 2, 6]],
]) {
  s.worker_rows.forEach((row, index) => row.running = running[index]);
  Object.assign(s.worker_rows[0], {
    hit_cached_tokens: cached, hit_prompt_tokens: prompt,
    counter_window: {ttft_mean_ms: ttft, ttft_mean_ms_count: n},
  });
}
await tick();
assert.equal($('endpoint').textContent, '2/3 routers reporting · 10 req/s');
assert.equal($('workers-title').textContent, 'Deployment fleet');
assert.match($('cards').innerHTML, /Healthy deployments/);
assert.match($('updated').title, /Snapshot age: 0 s/);
assert.deepEqual(cards(), ['4K', '12 / 4', '3 / 6', '82', '40', '78']);
assert.match($('balance').innerHTML, /Load ratio 3×/);
assert.match($('balance').innerHTML, /Metrics 4\/6/);
assert.match($('balance').innerHTML, /32\/48 healthy ranks/);
const load = renderedCharts.get('plot-running');
load.dispatchAction({type: 'dataZoom', start: 25, end: 75});
const before = $('cards').innerHTML;
toggle(name).trigger('click');
$('search').value = 'first'; $('search').trigger('input');
assert.equal($('cards').innerHTML, before);
assert.equal(load.getOption().dataZoom[0].start, 25);
$('settings-toggle').trigger('click');
fixture.keepalive = {editable: false, supported: false, models: [], settings: {mode: 'off', keepalive_models: null}};
await $('show-keepalive-settings').trigger('click');
assert.equal($('keepalive-router').value, name);
$('keepalive-router').value = 'first';
await $('keepalive-router').trigger('change');
assert.equal(fixture.requests.at(-1), '/settings/keepalive?router=first');
assert.equal($('cards').innerHTML, before);
second.age_seconds = 31;
await tick();
assert.deepEqual(cards(), ['1.5K', '3 / 0', '1 / 3', '10', '10', '25']);
fixture.snapshot.registry_ok = false;
await tick();
assert.equal($('endpoint').textContent, '0/3 routers reporting · 3 req/s');
assert.deepEqual(cards(), ['—', '— / —', '— / —', '—', '—', '—']);
$('language').value = 'zh-CN'; $('language').trigger('change');
assert.match($('endpoint').textContent, /0\/3 个 Router/);
assert.doesNotMatch($('worker-rows').innerHTML, />\s*(当前|概览)\s*</);
""",
            multiple=True,
            selected='second & "quoted"',
        )

    def test_fleet_keeps_previous_metrics_out_of_history_and_expires_between_polls(self):
        self.evaluate(
            r"""
const [first] = fixture.fleet;
const html = () => $('worker-rows').innerHTML;
const ageOneSecond = () => {
  now += 1000;
  intervals.find(timer => timer.delay === 1000).callback();
};
const at = fixture.history.at(-1).at;
assert.equal($('notice').hidden, true); // The third Router is still connecting.
first.previous = {...first.snapshot, age_seconds: 28, collected_at: at};
delete first.previous.router_url;
first.snapshot = {ts: '2026-10-25 12:00:28', age_seconds: 0, collected_at: at + 2,
  router_url: fixture.snapshot.router_url, registry_ok: false, by_model_stats: {}};
await tick();
assert.match(html(), /class="pill warn">Previous sample 12:00:00/);
assert.doesNotMatch(html().split('class="worker-router"')[1], /pill bad/);
assert.match(html(), /class="router-address">router:2730/);
assert.match($('endpoint').textContent, /1\/3 routers reporting/);
assert.match(html(), /healthy:4563/);
assert.match($('cards').innerHTML, />3K /);
assert.equal($('notice-text').textContent, 'Totals include previous samples.');
const chart = renderedCharts.get('plot-running');
const series = chart.getOption().series.find(s => s?.id === JSON.stringify(['first', 'a']));
assert.equal(series.data.at(-1)[0], (at + 2) * 1000);
assert.equal(series.data.at(-1)[1], null);
first.previous.age_seconds = 29;
await tick();
ageOneSecond();
assert.match(html(), /Previous sample 12:00:00/);
ageOneSecond();
assert.doesNotMatch(html(), /Previous sample|healthy:4563/);
assert.match(html(), /Stale snapshot/);
assert.doesNotMatch(html(), /Sample time<\/span><b>12:00:28/);
assert.match($('cards').innerHTML, />1.5K /);
assert.match($('notice-text').textContent, /Stale Routers/);
first.snapshot = fixture.snapshot;
delete first.previous;
await tick();
assert.equal($('notice').hidden, true);
assert.doesNotMatch(html(), /Stale snapshot|Previous sample/);
assert.match(html(), /healthy:4563/);
""",
            multiple=True,
            selected="first",
        )

    def test_fleet_uses_fresh_gateway_traffic_independently_of_worker_data(self):
        self.evaluate(
            r"""
const first = fixture.fleet[0];
fixture.fleet = [first];
first.previous = {...first.snapshot, age_seconds: 20, rps: 19};
first.snapshot = {ts: '2026-10-25 12:00:20', age_seconds: 1, registry_ok: false, rps: 0};
await tick();
assert.match($('endpoint').textContent, /· 0 req\/s$/);
assert.match($('worker-rows').innerHTML, /Previous sample/);
first.previous = {ts: first.previous.ts, age_seconds: 31};
first.snapshot.rps = 4;
await tick();
assert.match($('endpoint').textContent, /4 req\/s$/);
assert.match($('worker-rows').innerHTML, /Stale snapshot/);
delete first.previous;
first.snapshot.age_seconds = 30;
await tick();
assert.match($('endpoint').textContent, /4 req\/s$/);
now += 1000;
intervals.find(timer => timer.delay === 1000).callback();
assert.doesNotMatch($('endpoint').textContent, /req\/s/);
""",
            multiple=True,
        )

    def test_fleet_partial_rank_health_survives_missing_and_expired_worker_metrics(self):
        self.evaluate(
            r"""
const [first] = fixture.fleet;
const html = () => $('worker-rows').innerHTML;
first.interval = 15;
Object.assign(first.snapshot.summary, {ranks: 16, healthy_ranks: 14});
await tick();
assert.match(html(), /class="pill warn">14\/16 ranks/);
assert.match($('cards').innerHTML, />3K /);
first.previous = {...first.snapshot, age_seconds: 45, summary: {...first.snapshot.summary, healthy_ranks: 16}};
first.snapshot = {ts: '2026-10-25 12:00:45', age_seconds: 0, registry_ok: false,
  summary: {deployment_state: 'degraded', ranks: 16, healthy_ranks: 14, registered_ranks: 16, router_load: 0}};
await tick();
$('language').value = 'zh-CN'; $('language').trigger('change');
assert.match(html(), /上次采样 12:00:00/);
assert.match(html(), /class="pill warn">14\/16 Rank · 负载 0/);
assert.doesNotMatch(html(), /16\/16 Rank|注册表不可用|过期/);
assert.match($('notice-text').textContent, /含上次采样/);
assert.match($('balance').innerHTML, /30\/40 个健康 rank/);
first.snapshot.summary.healthy_ranks = 16;
await tick();
assert.match(html(), /16\/16 Rank · 负载 0/);
first.snapshot.summary.healthy_ranks = 14;
first.previous = {ts: first.previous.ts, age_seconds: 46};
first.snapshot.summary.router_load = 62;
await tick();
assert.match(html(), /快照已过期/);
assert.match(html(), /class="pill warn">14\/16 Rank · 负载 62/);
assert.doesNotMatch(html(), /上次采样|注册表不可用/);
assert.match($('notice-text').textContent, /过期/);
assert.match($('balance').innerHTML, /30\/40 个健康 rank/);
delete first.previous;
for (const deployment_state of ['retrying', 'unverified']) {
  first.snapshot.summary = {deployment_state};
  first.snapshot.age_seconds = 60;
  await tick();
  assert.doesNotMatch(html(), /过期/);
  assert.equal($('notice').hidden, true);
}
""",
            multiple=True,
            selected="first",
        )

    def test_trends_rotate_patterns_when_models_reuse_a_color(self):
        self.evaluate(r"""
const models = [...'abcdefghijklmnopq'];
fixture.history = [0, 2].map(offset => ({at: 1792900800 + offset,
  by_model: Object.fromEntries(models.map((model, i) => [model, {running: i, waiting: i}]))}));
await tick();
const plot = renderedCharts.get('plot-running');
const styles = chart => Array.from(chart.getOption().series.filter(Boolean),
  s => [s.itemStyle.color, String(s.lineStyle.type)]);
const initial = styles(plot);
assert.equal(initial.length, 17);
assert.equal(new Set(initial.map(pair => pair.join(':'))).size, 17);
const blue = initial[0][0];
assert.deepEqual(initial.filter(([color]) => color === blue).map(s => s[1]), ['solid', '6,3', '0.5,4']);
assert.deepEqual(styles(renderedCharts.get('plot-queue')), initial);
assert.match($('trend-legend').innerHTML, /stroke-dasharray="6 3"/);
// Both the plotted curve and its local legend sample inherit the dash pattern.
const dashed = $('plot-running').innerHTML.match(/<path[^>]*stroke-dasharray="6,3"[^>]*>/g);
assert.equal(dashed.filter(path => path.includes(blue)).length, 2);
const tip = plot.getOption().tooltip[0].formatter([{
  seriesName: 'i', color: blue, axisValue: 1792900800000, value: [1792900800000, 8],
}]);
assert.match(tip, /stroke-dasharray="6 3"/);
$('theme').value = 'dark'; $('theme').trigger('change');
const dark = styles(plot);
assert.notEqual(dark[0][0], initial[0][0]);
assert.deepEqual(dark.map(s => s[1]), initial.map(s => s[1]));
const picker = allElements().find(el => el.dataset.colorIndex === '1');
picker.value = dark[0][0].toUpperCase(); picker.trigger('change');
const same = styles(plot).filter(([color]) => color.toLowerCase() === dark[0][0]);
assert.equal(new Set(same.map(s => s[1])).size, 4);
$('reset-colors').trigger('click');
assert.deepEqual(styles(plot), dark);
""")

    def test_same_model_keeps_distinct_router_patterns_when_a_source_disappears(self):
        self.evaluate(
            r"""
const plot = renderedCharts.get('plot-running');
const pattern = name => plot.getOption().series.find(s => s?.id === JSON.stringify([name, 'a'])).lineStyle.type;
fixture.fleet.push(...['third', 'fourth'].map(name => ({name, interval: 2, snapshot: fixture.snapshot})));
await tick();
const routers = fixture.fleet.filter(t => t.name !== 'cold').map(t => t.name);
const before = routers.map(pattern);
assert.equal(new Set(before.map(p => JSON.stringify(p))).size, 4);
fixture.byRouter = new Map([['first', []]]);
await tick();
assert.deepEqual(routers.slice(1).map(pattern), before.slice(1));
assert.doesNotMatch($('plot-running').innerHTML, /NaN/);
""",
            multiple=True,
        )

    def test_trends_reuse_vacated_patterns_before_repeating(self):
        self.evaluate(
            r"""
const plot = renderedCharts.get('plot-running');
const router = name => ({name, interval: 2, snapshot: fixture.snapshot});
fixture.fleet = ['one', 'two', 'three', 'four'].map(router);
await tick();
const assertDistinct = count => {
  const lines = plot.getOption().series.filter(Boolean);
  assert.equal(lines.length, count);
  assert.equal(new Set(lines.map(s => s.itemStyle.color)).size, 1);
  assert.equal(new Set(lines.map(s => String(s.lineStyle.type))).size, count);
};
assertDistinct(8);
// After three Routers leave, reuse their patterns without moving the survivor.
const pattern = () => plot.getOption().series.find(s => s?.id === JSON.stringify(['one', 'a'])).lineStyle.type;
const survivor = pattern();
fixture.fleet = ['new', 'one'].map(router);
await tick();
assertDistinct(4);
assert.deepEqual(pattern(), survivor);
""",
            multiple=True,
            stored={"router-monitor-model-colors": '{"a":"#123456","b":"#123456"}'},
        )

    def test_fleet_trends_keep_live_samples_until_history_recovers(self):
        self.evaluate(
            r"""
const start = fixture.history[0].at;
const chart = renderedCharts.get('plot-running');
const values = () => chart.getOption().series.find(s => s?.id === JSON.stringify(['first', 'a'])).data;
fixture.byRouter = new Map([['first', fixture.history.slice(-1)]]);
await tick();
assert.doesNotMatch($('plot-running').innerHTML, /NaN/);
const original = context.fetch;
let rejectHistory;
context.fetch = (path, options) => {
  if (path.startsWith('/history') && !rejectHistory)
    return new Promise((_, reject) => {rejectHistory = reject;});
  return original(path, options);
};
fixture.failed = 'history';
const models = fixture.snapshot.by_model_stats;
for (const offset of [6, 8, 10]) {
  fixture.snapshot.collected_at = start + offset;
  fixture.snapshot.by_model_stats = offset === 8 ? {} : models;
  await tick();
}
rejectHistory(Error('offline'));
await flush();
assert.equal($('history-warning').hidden, false);
assert.equal(values().at(-2)[0], (start + 8) * 1000);
assert.equal(values().at(-2)[1], null);
assert.equal(values().at(-1)[0], (start + 10) * 1000);
fixture.failed = null;
fixture.byRouter.set('first', [0, 2, 4, 6, 8, 10].map(offset => ({
  at: start + offset, by_model: offset === 8 ? {} : models,
})));
await tick();
assert.equal(values().length, 6);
assert.equal($('history-warning').hidden, true);
""",
            multiple=True,
        )

    def test_fleet_changes_without_new_samples_and_gaps_in_comparison_tooltips(self):
        self.evaluate(
            r"""
const [first, second] = fixture.fleet;
const chart = renderedCharts.get('plot-running');
const sample = (at, running) => ({at, by_model: {a: {running}}});
fixture.byRouter = new Map([
  [first.name, [sample(100, 42), sample(120, 77)]],
  [second.name, [sample(101, 3), sample(119, 4)]],
]);
first.snapshot.collected_at = 120;
second.snapshot.collected_at = 119;
await tick();
const tooltip = chart.getOption().tooltip[0].formatter;
assert.match(tooltip([{axisValue: 101000}]), /<b>42<\/b>/);
assert.match(tooltip([{axisValue: 119000}]), /<b>77<\/b>/);
assert.doesNotMatch(tooltip([{axisValue: 110000}]), /<b>42<\/b>|<b>77<\/b>/);
fixture.requests = [];
fixture.fleet = [first, fixture.fleet[2]];
await tick();
assert.deepEqual(fixture.requests, ['/fleet']);
assert.equal(chart.getOption().series.filter(Boolean).length, 1);
assert.match($('trend-legend').innerHTML, />first<\/span>/);
assert.match($('trend-legend').innerHTML, /title="a · first"/);
assert.doesNotMatch($('trend-legend').innerHTML, /second/);
assert.equal(Number($('interval').value), 3.5);
""",
            multiple=True,
            stored={"router-monitor-interval": "3.5"},
        )

    def test_fleet_curves_share_model_colors_and_compare_independent_clocks(self):
        self.evaluate(
            r"""
const other = fixture.fleet[1].name;
const load = renderedCharts.get('plot-running');
const active = () => load.getOption().series.filter(Boolean);
const keys = attr => allElements().filter(e => attr in e.dataset);
const a1 = JSON.stringify(['first', 'a']), a2 = JSON.stringify([other, 'a']);
const get = id => active().find(item => item.id === id);
assert.equal(active().length, 4);
assert.equal(get(a1).itemStyle.color, '#aa9911');
assert.equal(get(a1).itemStyle.color, get(a2).itemStyle.color);
assert.notEqual(get(a1).lineStyle.type, get(a2).lineStyle.type);
assert.notEqual(active()[1].itemStyle.color, '#aa9911');
assert.notEqual(active()[1].itemStyle.color, 'bad');
assert.equal(keys('colorIndex').length, 4);
const picker = keys('colorIndex')[2];
picker.value = '#123abc'; picker.trigger('change');
assert.equal(JSON.parse(stored['router-monitor-model-colors']).a, '#123abc');
for (const plot of renderedCharts.values()) {
  const same = plot.getOption().series.filter(item => [a1, a2].includes(item.id));
  assert.equal(same.length, 2);
  assert.ok(same.every(item => item.itemStyle.color === '#123abc'));
}
const toggle = keys('seriesIndex')[0];
toggle.trigger('click');
assert.equal(get(a1), undefined);
assert.ok(get(a2));
await tick();
assert.equal(get(a1), undefined);
toggle.trigger('click');
assert.equal(get(a1).itemStyle.color, '#123abc');
$('theme').value = 'light'; $('theme').trigger('change');
assert.equal(get(a1).itemStyle.color, '#123abc');
$('reset-colors').trigger('click');
assert.equal(get(a1).itemStyle.color, '#3966eb');
assert.match($('trend-legend').innerHTML, /stroke-dasharray="6 3"/);
assert.equal($('reset-colors').hidden, true);
const at = fixture.history[0].at;
fixture.byRouter = new Map([[other, [1, 13].map(offset => ({
  at: at + offset, by_model: {a: {running: 95}},
}))]]);
await tick();
assert.equal(get(a1).data.length, 2);
assert.equal(get(a2).data.length, 2);
assert.equal(load.getOption().xAxis[0].min, at * 1000);
assert.equal(load.getOption().xAxis[0].max, (at + 13) * 1000);
const tooltip = load.getOption().tooltip[0].formatter;
const first = tooltip([{axisValue: at * 1000}]);
assert.match(first, /<b>95<\/b>/);
assert.match(first, /<b>1<\/b>/);
assert.match(first, /second &amp; &quot;quoted&quot;/);
assert.doesNotMatch(tooltip([{axisValue: (at + 13) * 1000}]), /<b>1<\/b>/);
fixture.failedRouter = other;
fixture.snapshot.collected_at = at + 4;
await tick();
assert.equal(get(a1).data.length, 3);
assert.equal(get(a2).data.length, 2);
assert.equal($('history-warning').hidden, false);
assert.match($('history-warning').textContent, /second/);
assert.equal($('status').textContent, 'Missing data'); // The cold Router has no snapshot yet.
fixture.failedRouter = undefined;
fixture.fleet[1].snapshot.collected_at = at + 13;
fixture.requests = [];
await tick();
assert.equal($('history-warning').hidden, true);
assert.deepEqual(fixture.requests, ['/fleet']);
assert.equal(get(a1).data.length, 3);
fixture.snapshot.collected_at = at + 8;
fixture.history = [0, 2, 4, 6, 8].map(offset => ({at: at + offset, by_model: fixture.snapshot.by_model_stats}));
await tick();
assert.ok(fixture.requests.includes('/history?n=4&router=first'));
assert.equal(get(a1).data.length, 5);
$('window').value = '10'; await $('window').trigger('change');
assert.ok(fixture.requests.includes('/history?n=300&router=first'));
assert.ok(fixture.requests.includes('/history?n=120&router=' + encodeURIComponent(other)));
""",
            multiple=True,
            stored={"router-monitor-model-colors": '{"a":"#aa9911","b":"bad"}'},
        )

    def test_single_named_router_scopes_requests_and_collapsed_models(self):
        self.evaluate(
            r"""
const scope = 'router=' + encodeURIComponent('proxy & quoted "name"\rdev');
assert.deepEqual(fixture.requests, ['/data?' + scope, '/history?n=150&' + scope]);
allElements().find(e => e.dataset.modelToggle === 'a').trigger('click');
assert.deepEqual(JSON.parse(stored['router-monitor-collapsed:' + scope]), ['a']);
fixture.keepalive = {editable: false, supported: false, models: [], settings: {mode: 'off', keepalive_models: null}};
$('settings-toggle').trigger('click');
await $('show-keepalive-settings').trigger('click');
assert.equal(fixture.requests.at(-1), '/settings/keepalive?' + scope);
""",
            router='proxy & quoted "name"\rdev',
        )

    def test_charts_preserve_zoom_selection_theme_and_gaps(self):
        self.evaluate(r"""
const load = renderedCharts.get('plot-running');
assert.equal(renderedCharts.size, 14);
for (const chart of renderedCharts.values()) {
  const series = chart.getOption().series;
  assert.deepEqual(Array.from(series, item => item.id), ['a', 'b']);
  assert.equal(series[0].itemStyle.color, load.getOption().series[0].itemStyle.color);
}
assert.equal(load.getOption().series[0].data[0][1], 1);
assert.equal(load.getOption().series[1].data[0][1], 2);
assert.equal(renderedCharts.get('plot-queue').getOption().series[1].data[0][1], 3);
assert.equal(renderedCharts.get('plot-kv').getOption().series[1].data[0][1], 70);
assert.equal(renderedCharts.get('plot-swa').getOption().series[1].data[0][1], 50);
assert.equal(renderedCharts.get('plot-success').getOption().series[1].data[0][1], 80);
load.dispatchAction({type: 'legendUnSelect', name: 'a'});
load.dispatchAction({type: 'dataZoom', start: 20, end: 80});
assert.equal(renderedCharts.get('plot-kv').getOption().dataZoom[0].start, 20);
// A temporary gap in B must not re-enable A in the local legend.
fixture.snapshot.by_model_stats.b.running = null;
await tick();
assert.equal(load.getOption().legend[0].selected.a, false);
assert.equal($('latest-running').textContent, '');
fixture.snapshot.by_model_stats.b.running = 2;
// A can also disappear from this metric and then return on the next poll.
fixture.snapshot.by_model_stats.a.running = null;
await tick();
fixture.snapshot.by_model_stats.a.running = 1;
await tick();
assert.equal(renderedCharts.get('plot-running'), load);
assert.equal(load.getOption().legend[0].selected.a, false);
$('language').value = 'zh-CN'; $('language').trigger('change');
assert.equal($('title-running').textContent, '运行请求');
assert.equal(load.getOption().legend[0].selected.a, false);
assert.equal(load.getOption().dataZoom[0].start, 20);
$('theme').value = 'light'; $('theme').trigger('change');
assert.equal(load.getOption().textStyle.color, '#23364b');
assert.equal(load.getOption().legend[0].selected.a, false);
fixture.history.push({at: fixture.history.at(-1).at + 60,
  by_model: {a: {...fixture.snapshot.by_model_stats.a, running: null}}});
await tick();
const data = load.getOption().series.find(series => series.id === 'a').data;
assert.equal(data.filter(point => point[1] === null).length, 2);
assert.equal(load.getOption().series.find(series => series.id === 'b').data.at(-1)[1], null);
assert.equal(load.getOption().series[0].connectNulls, false);
$('reset-zoom').trigger('click');
assert.equal(load.getOption().dataZoom[0].start, 0);
assert.equal(load.getOption().dataZoom[0].end, 100);
assert.equal(load.getOption().legend[0].selected.a, false);
""")

    def test_trends_omit_empty_series_and_keep_lines_when_zoomed(self):
        self.evaluate(r"""
fixture.history = Array.from({length: 180}, (_, i) => ({
  at: 1792900800 + i,
  by_model: {
    a: {kv_pct: i === 90 ? 9 : i % 2 * 2},
    unknown: {kv_pct: null, running: 0},
  },
}));
await tick();
const chart = renderedCharts.get('plot-kv');
const ids = plot => Array.from(renderedCharts.get(plot).getOption().series, item => item.id);
assert.deepEqual(ids('plot-kv'), ['a']);
assert.deepEqual(ids('plot-running'), ['unknown']);
assert.equal(renderedCharts.get('plot-running').getOption().series[0].data[0][1], 0);

const assertThinLine = () => {
  const series = chart.getOption().series[0];
  assert.equal(series.lineStyle.width, 1.8);
  assert.equal(series.lineStyle.cap, 'round');
  assert.ok(series.lineStyle.opacity > 0);
  assert.equal(series.showSymbol, false);
};
const data = chart.getOption().series[0].data;
assert.equal(data.length, fixture.history.length);
assert.equal(Math.max(...data.map(point => point[1])), 9);
assertThinLine();
chart.dispatchAction({type: 'dataZoom', start: 80, end: 100});
assertThinLine();
$('reset-zoom').trigger('click');
assertThinLine();

fixture.history.at(-1).by_model.unknown.kv_pct = 0;
await tick();
assert.deepEqual(ids('plot-kv'), ['a', 'unknown']);
assert.equal(chart.getOption().series[1].data.at(-1)[1], 0);
""")

    def test_trend_visibility_highlight_and_hover(self):
        self.evaluate(r"""
const running = renderedCharts.get('plot-running');
const chart = renderedCharts.get('plot-prefill');
const toggles = allElements().filter(el => 'seriesIndex' in el.dataset);
const actions = [];
for (const plot of [running, chart]) {
  const dispatch = plot.dispatchAction.bind(plot);
  plot.dispatchAction = (event, options) => {
    actions.push([event.type, event.seriesId]);
    dispatch(event, options);
  };
}
toggles[0].trigger('mouseenter');
toggles[0].trigger('mouseleave');
assert.deepEqual(actions, [['highlight', 'a'], ['highlight', 'a'], ['downplay', 'a'], ['downplay', 'a']]);
const tooltip = running.getOption().tooltip[0];
const html = tooltip.formatter([1, 12, null].map((value, i) => ({
  axisValue: 1792900800000, value: [1792900800000, value], seriesName: 'model' + i, color: 'blue',
})));
assert.match(html, /model1.*model0.*model2/);
assert.match(html, /<b>—<\/b>/);
for (const toggle of toggles) toggle.trigger('click');
assert.equal($('trend-running').hidden, false);
assert.equal(running.getOption().title[0].text, 'All series hidden');
toggles[0].trigger('click');
assert.ok(running.getOption().series.find(Boolean).areaStyle.color.colorStops);
toggles[1].trigger('click');
assert.ok(running.getOption().series.filter(Boolean).every(item => !item.areaStyle));

fixture.history = [0, 300].map(offset => ({
  at: 1792900800 + offset, by_model: {a: {running: 0, prefill_tokens: null}},
}));
await tick();
assert.equal($('trend-running').hidden, false);
assert.equal($('trend-prefill').hidden, false);
assert.equal(chart.getOption().title[0].show, true);
assert.match($('plot-prefill').innerHTML, /No data in this time range/);
assert.equal(chart.getOption().series.filter(Boolean).length, 0);
assert.equal(chart.getOption().xAxis[0].show, false);
assert.equal(chart.getOption().dataZoom[1].show, false);
assert.equal($('latest-prefill').textContent, '');
assert.equal($('latest-running').textContent, '0');
assert.equal(running.getOption().legend[0].show, false);
assert.equal(running.getOption().title[0].show, false);
// ECharts can snap to the synthetic break between samples.
const plot = $('plot-running');
plot.style = {setProperty() {}};
plot.onmouseenter();
running.dispatchAction({type: 'updateAxisPointer', x: running.convertToPixel({xAxisIndex: 0}, 1792900920000), y: 90});
assert.equal(plot.dataset.cursor, 'line');
assert.equal($('latest-running').textContent, '—');
plot.onmouseleave();
const format = running.getOption().xAxis[0].axisLabel.formatter;
assert.match(format(1792900800000), /^\d\d:\d\d$/);
running.dispatchAction({type: 'dataZoom', start: 20, end: 40});
assert.match(format(1792900800000), /^\d\d:\d\d:\d\d$/);
fixture.history.at(-1).by_model.a.prefill_tokens = 0;
await tick();
assert.equal($('trend-prefill').hidden, false);
assert.equal(chart.getOption().title[0].show, false);
assert.equal($('latest-prefill').textContent, '0');
assert.equal(chart.getOption().dataZoom[0].start, 20);
fixture.history = [];
await tick();
$('language').value = 'zh-CN'; $('language').trigger('change');
for (const [id, plot] of renderedCharts) {
  assert.equal($(id.replace('plot-', 'trend-')).hidden, false);
  assert.match($(id).innerHTML, /当前时段无数据/);
  assert.equal(plot.getOption().series.filter(Boolean).length, 0);
}
""")

    def test_trend_cursor_tracks_raw_samples_without_losing_spikes(self):
        self.evaluate(r"""
const at = 1792900800;
fixture.history = Array.from({ length: 3600 }, (_, i) => ({
  at: at + i * 2,
  by_model: {a: {
    metrics_workers: i === 999 || i === 1001 ? 0 : 1,
    running: i === 1000 ? 0 : i === 1001 ? null : 7,
    ttft_mean_ms: i === 1000 ? 115988 : i === 999 || i === 1001 ? null : 411.22,
  }},
}));
$('window').value = '120';
await $('window').trigger('change');
await flush();
const latency = renderedCharts.get('plot-ttft');
const load = renderedCharts.get('plot-running');
const running = $('plot-running');
const ttft = $('plot-ttft');
const extent = latency.getModel().getComponent('yAxis').axis.scale.getExtent();
assert.ok(extent[1] >= 115988, String(extent));
assert.equal(latency.getOption().series[0].markPoint.data[0].coord[1], 115988);
assert.equal($('latest-ttft').textContent, '411.22');
assert.equal($('note-ttft').textContent, 'ms');
const tip = latency.getOption().tooltip[0].formatter;
assert.match(tip([{axisValue: at * 1000, value: [at * 1000, 411.22], seriesName: 'a', color: 'blue'}]), /ms.*411\.22/);
for (const element of [running, ttft]) element.style = {setProperty(k, v) {this[k] = v;}};
const hover = i => load.trigger('updateaxispointer', {axesInfo: [{axisDim: 'x', value: (at + i * 2) * 1000}]});
running.onmouseenter();
hover(1000);
assert.equal($('latest-running').textContent, '0');
assert.equal(ttft.dataset.cursor, 'point');
assert.equal($('latest-ttft').textContent, '1.93');
assert.equal($('note-ttft').textContent, 'min');
assert.equal($('plot-prefill').dataset.cursor, undefined);
hover(1001);
assert.equal(ttft.dataset.cursor, 'line');
assert.equal($('latest-ttft').textContent, '—');
running.onmouseleave();
hover(1000); // A pending ECharts event must not bring the cursor back.
assert.equal(ttft.dataset.cursor, undefined);
assert.equal($('latest-running').textContent, '7');
assert.equal($('latest-ttft').textContent, '411.22');
load.dispatchAction({type: 'dataZoom', start: 25, end: 40});
ttft.ondblclick();
assert.equal(load.getOption().dataZoom[0].start, 0);
assert.equal(latency.getOption().dataZoom[0].end, 100);
""")

    def test_chart_units_follow_data_magnitude(self):
        self.evaluate(r"""
for (const [value, label, formatted] of [
  [500, 'ms', '500'], [15000, 's', '15'],
  [120000, 'min', '2'], [7200000, 'h', '2'],
]) {
  for (const sample of fixture.history)
    for (const model of Object.values(sample.by_model)) model.ttft_mean_ms = value;
  await tick();
  const option = renderedCharts.get('plot-ttft').getOption();
  assert.equal($('note-ttft').textContent, label);
  assert.equal(option.yAxis[0].axisLabel.formatter(value), formatted + (label === 'ms' ? '' : label));
  assert.match(option.tooltip[0].formatter([
    {axisValue: 1792900800000, value: [1792900800000, value], seriesName: 'a', color: 'blue'}
  ]), new RegExp('<b>' + formatted + '</b>'));
}
for (const sample of fixture.history)
  for (const model of Object.values(sample.by_model)) model.tps = 2500000;
await tick();
assert.equal($('note-throughput').textContent, 'M token/s');
assert.equal(renderedCharts.get('plot-throughput').getOption().yAxis[0].axisLabel.formatter(2500000), '2.5M');
assert.equal($('note-success').textContent, '%');
const throughput = renderedCharts.get('plot-throughput');
assert.equal(throughput.getOption().legend[0].formatter('a'), 'a  2.5');
const last = fixture.history.at(-1);
last.by_model = {...last.by_model, a: {...last.by_model.a, tps: null}};
await tick();
assert.equal(throughput.getOption().legend[0].formatter('a'), 'a  —');
""")

    def test_distinct_axis_ticks_and_disconnected_samples(self):
        self.evaluate(r"""
fixture.history = [0, 1, 2].map(i => ({
  at: 1792900800 + i * 30,
  by_model: {a: {running: 1000 + i, success_pct: 99.996 + i * 0.002, ttft_mean_ms: 120000 + i}},
}));
await tick();
for (const [key, first, second] of [['running', 1000, 1001], ['success', 99.996, 99.998], ['ttft', 120000, 120001]]) {
  const plot = renderedCharts.get('plot-' + key).getOption();
  const format = plot.yAxis[0].axisLabel.formatter;
  assert.notEqual(format(first), format(second));
  assert.equal(plot.series.find(Boolean).showSymbol, true);
}
for (const row of fixture.history)
  row.by_model = {a: {running: 1000}, b: {running: 1001}};
await tick();
const format = renderedCharts.get('plot-running').getOption().yAxis[0].axisLabel.formatter;
assert.notEqual(format(1000), format(1001));
for (const [i, row] of fixture.history.entries())
  row.by_model = {a: {running: 1 + i}, b: {running: 1000000 + i}};
await tick();
const plot = renderedCharts.get('plot-running');
plot.dispatchAction({type: 'legendUnSelect', name: 'b'});
const extent = plot.getModel().getComponent('yAxis').axis.scale.getExtent();
assert.ok(extent[1] >= 3 && extent[1] < 10, extent);
""")

    def test_short_metric_gaps_have_dashed_links_but_outages_do_not(self):
        self.evaluate(r"""
const cases = [
  {times: [0, 2, 4], values: [1, null, 3], links: 1},
  {times: [0, 6, 12, 18, 24, 30], values: [1, null, null, null, null, 3], links: 1},
  {times: [0, 8, 16, 24, 32], values: [1, null, null, null, 3], links: 0, latencyLinks: 1},
  {times: [0, 20, 22], values: [1, null, 3], links: 0},
  {times: [0, 2, 4], values: [1, null, 3], outage: true, links: 0},
  {times: [0, 2, 4], values: [1, null, 3], absent: true, links: 0},
];
for (const test of cases) {
  fixture.history = test.times.map((offset, index) => ({
    at: 1792900800 + offset,
    by_model: test.absent && index === 1 ? {} : {a: {
      ...fixture.snapshot.by_model_stats.a,
      running: test.values[index],
      ttft_mean_ms: test.values[index],
      metrics_workers: test.outage && index === 1 ? 0 : 1,
    }},
  }));
  await tick();
  const series = renderedCharts.get('plot-running').getOption().series[0];
  assert.equal(series.markLine.data.length, test.links);
  const latency = renderedCharts.get('plot-ttft').getOption().series[0];
  assert.equal(latency.markLine.data.length, test.latencyLinks ?? test.links);
  assert.equal(latency.markLine.lineStyle.type, 'solid');
  assert.equal(latency.data[1][1], null);

  assert.equal(series.data[1][1], null);
  assert.equal(series.connectNulls, false);
  if (test.links) {
    assert.equal(series.markLine.lineStyle.type, 'dashed');
    assert.equal(series.markLine.silent, true);
    assert.equal(series.markLine.data[0][0].coord[1], 1);
    assert.equal(series.markLine.data[0][1].coord[1], 3);
  }
}
""")

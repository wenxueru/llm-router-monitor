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
      if (attrs.id || attrs['data-worker'] || attrs['data-model-toggle']) this.children.push(new Element(attrs));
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
  addEventListener() {},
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
let nextTimer = 0;
const timers = new Map();
const context = {
  document, matchMedia: () => media,
  ResizeObserver: class { observe() {} },
  getComputedStyle: () => ({columnGap: '12px', getPropertyValue: key => {
    const light = root.dataset.theme === 'light';
    return ({
      '--text': light ? '#23364b' : '#e2eaf3', '--muted': light ? '#66788c' : '#93a4ba',
      '--panel': light ? '#fff' : '#111a27', '--inset': light ? '#f7f9fc' : '#0d1521',
      '--line': light ? '#dbe3ed' : '#243247', '--blue': light ? '#286ac0' : '#79b8ff',
      '--green': '#6ad4b1', '--purple': '#bd9bfa', '--amber': '#edbd74', '--red': '#f48b98', '--cyan': '#76cdd6',
    })[key];
  }}),
  localStorage: {
    getItem: key => {if (input.blocked) throw Error('blocked'); return stored[key] ?? null;},
    setItem: (key, value) => {if (input.blocked) throw Error('blocked'); stored[key] = value;},
  },
  Option: function(text, value) {return Object.assign(new Element(), {text, value});},
  setTimeout: (callback, delay) => {timers.set(++nextTimer, {callback, delay}); return nextTimer;},
  clearTimeout: id => timers.delete(id), setInterval() {}, AbortController,
  fetch: async (path, options) => {
    fixture.requests.push(path);
    if (path.startsWith('/settings/keepalive')) {
      if (options.method === 'PUT') fixture.keepalive.settings = JSON.parse(options.body);
      return {ok: true, json: async () => fixture.keepalive};
    }
    if (fixture.failed === 'all' || fixture.failed === 'history' && path.startsWith('/history')) throw Error('offline');
    return {ok: true, json: async () => path.split('?')[0] === '/data' ? fixture.snapshot : fixture.history};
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
const initialGlobals = Object.keys(context).sort();
for (const script of input.scripts)
  if (script.id !== 'echarts-vendor') vm.runInContext(script.code, context);
const flush = () => new Promise(resolve => setImmediate(resolve));
(async () => {
  await flush();
  const $ = id => elements.get(id);
  const workerButton = url => allElements().find(element => element.dataset.worker === encodeURIComponent(url));
  const tick = async (delay = Number($('interval').value) * 1000) => {
    const [id, timer] = [...timers].find(([, timer]) => timer.delay === delay);
    timers.delete(id);
    await timer.callback();
  };
  ASSERTIONS
  for (const chart of renderedCharts.values()) chart.dispose();
  console.log('passed');
})().catch(error => {console.error(error); process.exitCode = 1;});
"""


@unittest.skipUnless(shutil.which("node"), "Node.js is needed to exercise the dashboard")
class DashboardTests(unittest.TestCase):
    @staticmethod
    def render_dashboard(name):
        config = MonitorConfig(host="router", interval=2, history_window=5)
        app = create_dashboard({name: RouterTarget(config)})
        with TestClient(app) as client:
            response = client.get("/")
            response.raise_for_status()
            return DashboardParser(response.text)

    @classmethod
    def setUpClass(cls):
        cls.dashboard = cls.render_dashboard("")

    def evaluate(self, assertions, *, stored=None, blocked=False, dark=False, router=""):
        dashboard = self.render_dashboard(router) if router else self.dashboard
        result = subprocess.run(
            ["node", "-e", HARNESS.replace("ASSERTIONS", assertions)],
            input=json.dumps({
                "elements": dashboard.elements,
                "scripts": dashboard.scripts,
                "stored": stored or {},
                "blocked": blocked,
                "dark": dark,
            }),
            text=True,
            capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr[-8000:])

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
assert.equal($('unhealthy-rows').hidden, true);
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
$('unhealthy-toggle').focus();
$('unhealthy-toggle').trigger('click');
assert.equal(document.activeElement, $('unhealthy-toggle'));
assert.match($('unhealthy-rows').innerHTML, />b<\/td>/);
assert.match($('unhealthy-rows').innerHTML, /unavailable:4563/);
workerButton('http://warning:4563').focus();
workerButton('http://warning:4563').trigger('click');
await tick();
assert.equal(document.activeElement, workerButton('http://warning:4563'));
assert.match($('worker-rows').innerHTML, /Request success 70%/);
$('model').value = 'b'; $('model').trigger('change');
$('language').value = 'zh-CN'; $('language').trigger('change');
assert.equal($('model').value, 'b');
assert.equal($('worker-rows').innerHTML.split('<tr class="worker-model">').length, 2);
assert.match($('worker-rows').innerHTML, />b<\/span>[\s\S]*>总计<\/span>[\s\S]*>0\/2<\/span>/);
assert.equal($('status').textContent, '实时');
assert.equal($('unhealthy-rows').hidden, false);
assert.match($('worker-rows').innerHTML, /请求成功率 70%/);
assert.doesNotMatch($('worker-rows').innerHTML, /healthy:4563/);
assert.equal(stored['router-monitor-language'], 'zh-CN');
$('theme').value = 'light'; $('theme').trigger('change');
assert.equal(root.dataset.theme, 'light');
assert.equal(stored['router-monitor-theme'], 'light');
$('search').value = 'missing'; $('search').trigger('input');
assert.match($('worker-rows').innerHTML, /无匹配项/);
assert.equal($('unhealthy-group').hidden, true);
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
$('unhealthy-toggle').trigger('click');
toggle('b').trigger('click');
assert.equal(toggle('b').getAttribute('aria-expanded'), 'false');
assert.equal(toggle('a').getAttribute('aria-expanded'), 'true');
assert.match(html(), /healthy:4563/);
assert.doesNotMatch(html(), /warning:4563|Request success/);
assert.doesNotMatch($('unhealthy-rows').innerHTML, /unavailable:4563/);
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
assert.ok(!order.includes('gone'));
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
                "router-monitor-trends": '{"order":["running","gone","running"],"width":360}',
            },
        )

    def test_worker_badges_explain_health_in_both_languages(self):
        self.evaluate(r"""
const worker = fixture.snapshot.worker_rows[1];
for (const [ranks, level, english, chinese] of [
  [7, 0, 'Rank unhealthy', 'rank 不健康'],
  [8, 1, 'Slow compute', '计算慢'],
  [8, 89, 'Slow compute', '计算慢'],
  [8, 90, 'High request error rate', '请求错误率高'],
  [8, 99.9, 'High request error rate', '请求错误率高'],
  [8, 100, 'Suspected stall', '疑似卡住'],
  [7, 91, 'Rank unhealthy · High request error rate', 'rank 不健康 · 请求错误率高'],
  [8, null, 'High request error rate', '请求错误率高'],
]) {
  worker.healthy_ranks = ranks;
  worker.health_level = level;
  for (const [language, label] of [['en', english], ['zh-CN', chinese]]) {
    $('language').value = language; $('language').trigger('change');
    assert.ok($('worker-rows').innerHTML.includes('>' + label + '</span>'), label);
    const title = language === 'en' ? ranks + '/8 healthy ranks' : ranks + '/8 个健康 rank';
    assert.ok($('worker-rows').innerHTML.includes('title="' + title + '">' + ranks + '/8</span>'));
  }
}
assert.match($('worker-rows').innerHTML, /健康/);
$('unhealthy-toggle').trigger('click');
assert.match($('unhealthy-rows').innerHTML, /rank 不健康/);
""")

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
assert.match($('worker-rows').innerHTML, /title="未提供 rank 健康状态">—/);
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
await tick(0);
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

assert.equal($('history-count').textContent, '2 samples');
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
assert.equal($('status').textContent, 'Partial connection');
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
for (const [failure, message] of [
  ['history', 'History unavailable'], ['all', 'Service unavailable'],
]) {
  $('dismiss-notice').trigger('click');
  fixture.failed = failure;
  await tick();
  assert.equal($('notice').hidden, false);
  assert.equal($('status').textContent, 'Disconnected');
  assert.equal($('notice-text').textContent, message);
  assert.equal($('history-count').textContent, '2 samples');
  assert.match($('worker-rows').innerHTML, /warning:4563/);
}
fixture.snapshot.prom_ok = true;
fixture.failed = null;
await tick();
assert.equal($('status').textContent, 'Live');
assert.equal($('notice').hidden, true);
$('health').value = 'unhealthy'; $('health').trigger('change');
assert.equal($('unhealthy-rows').hidden, false);
assert.match($('worker-rows').innerHTML, /warning:4563/);
await tick();
assert.deepEqual(fixture.requests.slice(-2), ['/data', '/history?n=3615']);
assert.equal($('status').textContent, 'Live');
""",
            stored={"router-monitor-window": "180"},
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
assert.equal(renderedCharts.size, 15);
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
  assert.equal(series.lineStyle.width, 1.5);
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
  assert.equal(option.yAxis[0].axisLabel.formatter(value), formatted);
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

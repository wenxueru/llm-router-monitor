const { randomBytes } = require('node:crypto');
const vscode = require('vscode');

function activate(context) {
  const panels = new Map();
  const chinese = vscode.env.language.startsWith('zh');
  context.subscriptions.push(vscode.commands.registerCommand('llmRouterMonitor.open', async () => {
    const port = await vscode.window.showInputBox({
      title: 'LLM Router Monitor',
      prompt: chinese ? '输入本机端口或 SSH 转发后的本地端口' : 'Local or forwarded port on this computer',
      value: context.workspaceState.get('port', '8899'),
      validateInput: value => /^[1-9]\d{0,4}$/.test(value) && Number(value) <= 65535
        ? undefined : (chinese ? '请输入 1 到 65535 之间的端口号' : 'Enter a port from 1 to 65535'),
    });
    if (!port) return;
    await context.workspaceState.update('port', port);
    const existing = panels.get(port);
    if (existing) {
      existing.reveal();
      await existing.webview.postMessage({type: 'rmon:retry'});
      return;
    }

    // The UI extension uses the local end of a tunnel, even in a Remote SSH window.
    const origin = new URL('http://127.0.0.1:' + port).origin;
    const panel = vscode.window.createWebviewPanel(
      'llmRouterMonitor.dashboard', 'Router Monitor · ' + port, vscode.ViewColumn.Active,
      { enableScripts: true, retainContextWhenHidden: true, localResourceRoots: [] },
    );
    panels.set(port, panel);
    panel.onDidDispose(() => panels.delete(port));
    const nonce = randomBytes(16).toString('base64');
    panel.webview.html = `<!doctype html>
      <html><head>
        <meta http-equiv="Content-Security-Policy" content="default-src 'none'; frame-src ${origin}; style-src 'unsafe-inline'; script-src 'nonce-${nonce}'">
        <style>
          html,body,iframe { width:100%; height:100%; padding:0; margin:0; border:0; display:block; background:transparent }
          iframe { color-scheme:light }
          .vscode-dark iframe,.vscode-high-contrast:not(.vscode-high-contrast-light) iframe { color-scheme:dark }
        </style>
      </head><body>
        <iframe title="Router Monitor" sandbox="allow-scripts allow-same-origin allow-forms"></iframe>
        <script nonce="${nonce}">
          const frame = document.querySelector('iframe');
          const scheme = () => getComputedStyle(frame).colorScheme;
          const sync = () => frame.contentWindow.postMessage({type: 'rmon:theme', theme: scheme()}, '${origin}');
          frame.addEventListener('load', sync);
          new MutationObserver(sync).observe(document.body, {attributes: true, attributeFilter: ['class']});
          let ready = false;
          const openDashboard = () => frame.src = '${origin}/?embed=vscode&lang=${chinese ? 'zh-CN' : 'en'}&theme=' + scheme();
          window.addEventListener('message', ({source, origin, data}) => {
            if (source === frame.contentWindow) {
              if (origin === '${origin}' && data?.type === 'rmon:ready') ready = true;
            } else if (data?.type === 'rmon:retry' && !ready) {
              openDashboard();
            }
          });
          openDashboard();
        </script>
      </body></html>`;
  }));
  context.subscriptions.push({dispose() { for (const panel of panels.values()) panel.dispose(); }});
}

module.exports = { activate };

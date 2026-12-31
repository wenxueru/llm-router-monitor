# LLM Router Monitor for VS Code

Open a running [LLM Router Monitor](https://github.com/wenxueru/llm-router-monitor) dashboard in an editor tab. The view follows the editor theme by default. Choose **Light**, **Dark** or **Follow editor** in **Settings → Display → Color theme**. Panels stay translucent and dialogs stay solid. A regular browser tab keeps its own background and theme preferences.

1. [Start the monitor](https://github.com/wenxueru/llm-router-monitor/blob/main/README.md#quickstart) on a host that can reach your routers. For a remote workspace, forward the dashboard port in the **Ports** view.
2. Download the matching `.vsix` from [GitHub Releases](https://github.com/wenxueru/llm-router-monitor/releases). Run **Extensions: Install from VSIX...** in your local VS Code and select the file.
3. Run **LLM Router Monitor: Open Dashboard** from the Command Palette.
4. Enter the local port. The default is `8899`. For a forwarded port, use the number in **Forwarded Address**.

After upgrading the monitor, restart it and reload the dashboard. If the port was unavailable, forward it and run **Open Dashboard** again to retry in the same tab.

The extension runs locally and remembers the last port for each workspace. It connects to `127.0.0.1` and leaves the monitor running when you close the tab.

## Build from source

Run these commands from the repository root with Node.js and `@vscode/vsce` installed.

```sh
mkdir -p dist/vscode
cp LICENSE vscode/package.json vscode/extension.cjs vscode/README.md dist/vscode/
(cd dist/vscode && vsce package --no-dependencies --out ../llm-router-monitor.vsix)
code --install-extension dist/llm-router-monitor.vsix
```

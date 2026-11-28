"use strict";

const vscode = require("vscode");
const fs = require("fs");
const path = require("path");
const os = require("os");

const MAX_ITEMS = 2000;
const MAX_MESSAGE_LENGTH = 2000;

function outputDirectory() {
    const appData = process.env.APPDATA || path.join(os.homedir(), "AppData", "Roaming");
    return path.join(appData, "VSCodeMCPBridge", "diagnostics");
}

function severityName(severity) {
    switch (severity) {
        case vscode.DiagnosticSeverity.Error: return "error";
        case vscode.DiagnosticSeverity.Warning: return "warning";
        case vscode.DiagnosticSeverity.Information: return "information";
        case vscode.DiagnosticSeverity.Hint: return "hint";
        default: return null;
    }
}

function relativeFile(uri, folder) {
    if (uri.scheme !== "file") return null;
    const relative = path.relative(folder.uri.fsPath, uri.fsPath);
    if (!relative || relative === "." || relative.startsWith("..") || path.isAbsolute(relative)) return null;
    return relative.split(path.sep).join("/");
}

function collect(folder) {
    const output = [];
    for (const [uri, entries] of vscode.languages.getDiagnostics()) {
        const file = relativeFile(uri, folder);
        if (!file) continue;
        for (const item of entries) {
            const severity = severityName(item.severity);
            if (!severity) continue;
            const range = item.range;
            output.push({
                severity,
                path: file,
                range: {
                    start_line: range.start.line + 1,
                    start_character: range.start.character + 1,
                    end_line: range.end.line + 1,
                    end_character: range.end.character + 1
                },
                message: String(item.message || "").slice(0, MAX_MESSAGE_LENGTH),
                source: String(item.source || "").slice(0, 120),
                code: item.code == null ? "" : String(
                    typeof item.code === "object" ? item.code.value : item.code
                ).slice(0, 120)
            });
            if (output.length >= MAX_ITEMS) return output;
        }
    }
    return output;
}

async function writeSnapshot(folder) {
    const project = path.basename(folder.uri.fsPath);
    if (!/^[A-Za-z0-9._ -]{1,120}$/.test(project) || project === "." || project === "..") return;

    const directory = outputDirectory();
    await fs.promises.mkdir(directory, { recursive: true });
    const destination = path.join(directory, project + ".json");
    const temporary = destination + "." + process.pid + ".tmp";
    const snapshot = {
        schema_version: 1,
        workspace: path.resolve(folder.uri.fsPath),
        generated_at: new Date().toISOString(),
        diagnostics: collect(folder)
    };
    await fs.promises.writeFile(temporary, JSON.stringify(snapshot), "utf8");
    await fs.promises.rename(temporary, destination);
}

async function refreshAll() {
    const folders = vscode.workspace.workspaceFolders || [];
    await Promise.all(folders.map(writeSnapshot));
}

function activate(context) {
    const refresh = () => refreshAll().catch(error =>
        console.error("[VS Code MCP Bridge] Diagnostics export failed:", error)
    );

    context.subscriptions.push(
        vscode.languages.onDidChangeDiagnostics(refresh),
        vscode.workspace.onDidChangeWorkspaceFolders(refresh),
        vscode.commands.registerCommand("vscodeMcpBridge.refreshDiagnostics", async () => {
            await refreshAll();
            vscode.window.showInformationMessage("VS Code MCP Bridge diagnostics refreshed.");
        })
    );

    refresh();
    const timer = setInterval(refresh, 30000);
    context.subscriptions.push({ dispose: () => clearInterval(timer) });
}

function deactivate() {}

module.exports = { activate, deactivate };

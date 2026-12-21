"use strict";

const vscode = require("vscode");
const fs = require("fs");
const path = require("path");
const os = require("os");
const crypto = require("crypto");

const MAX_ITEMS = 2000;
const MAX_MESSAGE_LENGTH = 2000;
const EDITOR_POLL_MS = 200;
const STATUS_POLL_MS = 2000;
const MAX_REQUEST_BYTES = 128 * 1024;

function outputDirectory() {
    const appData = process.env.APPDATA || path.join(os.homedir(), "AppData", "Roaming");
    return path.join(appData, "VSCodeMCPBridge", "diagnostics");
}

function editorDirectory() {
    const appData = process.env.APPDATA || path.join(os.homedir(), "AppData", "Roaming");
    return path.join(appData, "VSCodeMCPBridge", "editor");
}

function workspaceKey(folder) {
    const normalized = path.resolve(folder.uri.fsPath).replace(/\\/g, "/").toLowerCase();
    return crypto.createHash("sha256").update(normalized, "utf8").digest("hex");
}

function sameWorkspacePath(left, right) {
    const first = path.resolve(left);
    const second = path.resolve(right);
    return process.platform === "win32"
        ? first.toLowerCase() === second.toLowerCase()
        : first === second;
}

function isInside(root, target) {
    const relative = path.relative(root, target);
    return relative !== "" && relative !== "." && relative !== ".." && !relative.startsWith(".." + path.sep) &&
        !path.isAbsolute(relative);
}

function safeProjectPath(folder, relativePath, mustExist) {
    if (typeof relativePath !== "string" || !relativePath || path.isAbsolute(relativePath) ||
        relativePath.includes("\0") || relativePath.split(/[\\/]/).includes("..")) {
        throw new Error("Invalid relative project path.");
    }
    const root = path.resolve(folder.uri.fsPath);
    const target = path.resolve(root, relativePath);
    if (!isInside(root, target)) throw new Error("Path is outside the workspace.");
    const parts = path.relative(root, target).split(path.sep);
    let current = root;
    for (const part of parts) {
        if ([".git", ".venv", "venv", "node_modules", "__pycache__", "dist", "build", "target", ".next"].includes(part.toLowerCase())) {
            throw new Error("Access to excluded directories is blocked.");
        }
        current = path.join(current, part);
        try {
            const metadata = fs.lstatSync(current);
            if (metadata.isSymbolicLink() || (process.platform === "win32" && (metadata.attributes & 0x400))) {
                throw new Error("Symbolic links and reparse points are blocked.");
            }
        } catch (error) {
            if (error.code !== "ENOENT") throw error;
            if (mustExist) throw new Error("The requested file does not exist.");
        }
    }
    return target;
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
    if (!isInside(folder.uri.fsPath, uri.fsPath)) return null;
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

function delay(ms) {
    return new Promise(resolve => setTimeout(resolve, ms));
}

function activate(context) {
    const refresh = () => refreshAll().catch(error =>
        console.error("[VS Code MCP Bridge] Diagnostics export failed:", error)
    );

    const subscriptions = [];
    const activeTyping = new Map();
    const applyingEdits = new Set();

    function pathsFor(folder) {
        const key = workspaceKey(folder);
        const base = editorDirectory();
        return {
            key,
            commands: path.join(base, "commands", key),
            responses: path.join(base, "responses"),
            status: path.join(base, "status", key + ".json")
        };
    }

    async function writeJsonAtomic(destination, payload) {
        await fs.promises.mkdir(path.dirname(destination), { recursive: true });
        const temporary = destination + "." + process.pid + "." + crypto.randomBytes(6).toString("hex") + ".tmp";
        await fs.promises.writeFile(temporary, JSON.stringify(payload), { flag: "wx" });
        await fs.promises.rename(temporary, destination);
    }

    function updateStatus(folder) {
        const paths = pathsFor(folder);
        const payload = {
            schema_version: 1,
            workspace: path.resolve(folder.uri.fsPath),
            focused: Boolean(vscode.window.state.focused),
            updated_at: Date.now() / 1000,
            active_file: vscode.window.activeTextEditor &&
                isInside(folder.uri.fsPath, vscode.window.activeTextEditor.document.uri.fsPath)
                ? path.relative(folder.uri.fsPath, vscode.window.activeTextEditor.document.uri.fsPath).split(path.sep).join("/")
                : null
        };
        writeJsonAtomic(paths.status, payload).catch(error =>
            console.error("[VS Code MCP Bridge] Editor status export failed:", error)
        );
    }

    function markUserActivity(document) {
        if (!document || document.uri.scheme !== "file") return;
        const operation = activeTyping.get(document.uri.toString());
        if (operation) operation.cancelled = true;
    }

    async function openFile(folder, args) {
        const target = safeProjectPath(folder, args.path, true);
        const document = await vscode.workspace.openTextDocument(vscode.Uri.file(target));
        const editor = await vscode.window.showTextDocument(document, { preview: false, preserveFocus: false });
        return { status: "opened", path: args.path, active: vscode.window.activeTextEditor === editor };
    }

    async function closeFile(folder, args) {
        const target = safeProjectPath(folder, args.path, true);
        const tab = vscode.window.tabGroups.all
            .flatMap(group => group.tabs)
            .find(item => item.input instanceof vscode.TabInputText &&
                sameWorkspacePath(item.input.uri.fsPath, target));
        if (!tab) return { status: "not_open", path: args.path };
        const closed = await vscode.window.tabGroups.close(tab);
        return { status: closed ? "closed" : "close_cancelled", path: args.path };
    }

    async function typeFile(folder, args) {
        if (!vscode.window.state.focused) return { status: "not_focused", message: "VS Code is not focused; use the fast write_file tool." };
        if (typeof args.content !== "string" || args.content.length > 20000) {
            throw new Error("Visible typing content must be a string of at most 20,000 characters.");
        }
        const speed = Number(args.typing_speed);
        if (!Number.isInteger(speed) || speed < 40 || speed > 100) {
            throw new Error("typing_speed must be an integer between 40 and 100 characters per second.");
        }

        const target = safeProjectPath(folder, args.path, false);
        if (!fs.existsSync(path.dirname(target))) {
            throw new Error("The parent directory must exist before visible typing can create a file.");
        }
        if (!fs.existsSync(target)) {
            await fs.promises.writeFile(target, "", { flag: "wx" });
        }
        const uri = vscode.Uri.file(target);
        const document = await vscode.workspace.openTextDocument(uri);
        const editor = await vscode.window.showTextDocument(document, { preview: false, preserveFocus: false });
        if (!vscode.window.state.focused) return { status: "not_focused", message: "VS Code lost focus before typing began." };

        const documentKey = document.uri.toString();
        const operation = { cancelled: false };
        const previous = activeTyping.get(documentKey);
        if (previous) previous.cancelled = true;
        activeTyping.set(documentKey, operation);

        try {
            applyingEdits.add(documentKey);
            const cleared = await editor.edit(builder => {
                const fullRange = new vscode.Range(
                    document.positionAt(0),
                    document.positionAt(document.getText().length)
                );
                builder.delete(fullRange);
            });
            applyingEdits.delete(documentKey);
            if (!cleared) throw new Error("VS Code could not prepare the document for visible typing.");

            const interval = 1000 / speed;
            let position = new vscode.Position(0, 0);
            for (const character of args.content) {
                if (operation.cancelled || !vscode.window.state.focused ||
                    vscode.window.activeTextEditor !== editor || editor.document.isClosed) {
                    return {
                        status: "cancelled",
                        typed_characters: document.getText().length,
                        total_characters: args.content.length,
                        message: "Visible typing stopped because focus changed or the document was edited."
                    };
                }
                applyingEdits.add(documentKey);
                const inserted = await editor.edit(builder => builder.insert(position, character));
                applyingEdits.delete(documentKey);
                if (!inserted) throw new Error("VS Code rejected a visible typing edit.");
                position = document.positionAt(document.offsetAt(position) + character.length);
                if (character !== "\n" && character !== "\r") await delay(interval);
            }
            return { status: "typed", typed_characters: args.content.length, total_characters: args.content.length, typing_speed: speed };
        } finally {
            applyingEdits.delete(documentKey);
            if (activeTyping.get(documentKey) === operation) activeTyping.delete(documentKey);
        }
    }

    async function processRequest(folder, requestPath) {
        let request;
        try {
            const metadata = await fs.promises.lstat(requestPath);
            if (!metadata.isFile() || metadata.isSymbolicLink() || metadata.size > MAX_REQUEST_BYTES) {
                throw new Error("Invalid editor request file.");
            }
            request = JSON.parse(await fs.promises.readFile(requestPath, "utf8"));
            if (!request || request.schema_version !== 1 ||
                typeof request.request_id !== "string" ||
                !sameWorkspacePath(request.workspace, folder.uri.fsPath) ||
                !request.arguments || typeof request.arguments !== "object") {
                throw new Error("Invalid editor request payload.");
            }

            let result;
            switch (request.command) {
                case "open_file": result = await openFile(folder, request.arguments); break;
                case "close_file": result = await closeFile(folder, request.arguments); break;
                case "type_file": result = await typeFile(folder, request.arguments); break;
                default: throw new Error("Unsupported editor command.");
            }
            await writeJsonAtomic(
                path.join(pathsFor(folder).responses, request.request_id + ".json"),
                { request_id: request.request_id, ...result }
            );
        } catch (error) {
            if (request && typeof request.request_id === "string") {
                await writeJsonAtomic(
                    path.join(pathsFor(folder).responses, request.request_id + ".json"),
                    { request_id: request.request_id, status: "error", message: String(error.message || error).slice(0, 1000) }
                ).catch(writeError => console.error("[VS Code MCP Bridge] Response write failed:", writeError));
            } else {
                console.error("[VS Code MCP Bridge] Invalid editor request:", error);
            }
        } finally {
            await fs.promises.unlink(requestPath).catch(() => {});
        }
    }

    const busyRequests = new Set();
    const lastStatusWrite = new Map();
    async function pollEditorCommands() {
        for (const folder of vscode.workspace.workspaceFolders || []) {
            const paths = pathsFor(folder);
            await fs.promises.mkdir(paths.commands, { recursive: true });
            let names;
            try {
                names = await fs.promises.readdir(paths.commands);
            } catch (error) {
                console.error("[VS Code MCP Bridge] Editor command polling failed:", error);
                continue;
            }
            for (const name of names) {
                if (!/^[a-f0-9]{32}\.json$/.test(name)) continue;
                const requestPath = path.join(paths.commands, name);
                if (busyRequests.has(requestPath)) continue;
                busyRequests.add(requestPath);
                processRequest(folder, requestPath).finally(() => busyRequests.delete(requestPath));
            }
            const lastWrite = lastStatusWrite.get(paths.key) || 0;
            if (Date.now() - lastWrite >= STATUS_POLL_MS) {
                lastStatusWrite.set(paths.key, Date.now());
                updateStatus(folder);
            }
        }
    }

    subscriptions.push(
        vscode.languages.onDidChangeDiagnostics(refresh),
        vscode.workspace.onDidChangeWorkspaceFolders(refresh),
        vscode.window.onDidChangeWindowState(() => {
            for (const folder of vscode.workspace.workspaceFolders || []) updateStatus(folder);
        }),
        vscode.window.onDidChangeActiveTextEditor(() => {
            for (const folder of vscode.workspace.workspaceFolders || []) updateStatus(folder);
        }),
        vscode.workspace.onDidChangeTextDocument(event => {
            const key = event.document.uri.toString();
            if (!applyingEdits.has(key)) markUserActivity(event.document);
        }),
        vscode.commands.registerCommand("vscodeMcpBridge.refreshDiagnostics", async () => {
            await refreshAll();
            vscode.window.showInformationMessage("VS Code MCP Bridge diagnostics refreshed.");
        }),
        vscode.commands.registerCommand("vscodeMcpBridge.cancelVisibleTyping", () => {
            for (const operation of activeTyping.values()) operation.cancelled = true;
            vscode.window.showInformationMessage("VS Code MCP Bridge: visible typing cancellation requested.");
        })
    );

    const refreshTimer = setInterval(refresh, 30000);
    const editorTimer = setInterval(() => {
        pollEditorCommands().catch(error =>
            console.error("[VS Code MCP Bridge] Editor polling failed:", error)
        );
    }, EDITOR_POLL_MS);
    subscriptions.push(
        { dispose: () => clearInterval(refreshTimer) },
        { dispose: () => clearInterval(editorTimer) }
    );

    context.subscriptions.push(...subscriptions);
    refresh();
    pollEditorCommands().catch(error => console.error("[VS Code MCP Bridge] Initial editor poll failed:", error));
}

function deactivate() {}

module.exports = { activate, deactivate };

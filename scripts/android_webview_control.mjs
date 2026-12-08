// Use the debug APK's WebView inspector to scroll or tap a rendered control by its HTML ID.
import { execFileSync } from 'node:child_process';
import { on, once } from 'node:events';

const [adbPath, packageName, action, resourceId] = process.argv.slice(2);
if (!adbPath || !packageName || !['scroll', 'tap'].includes(action) || !resourceId) {
    throw new Error('Usage: android_webview_control.mjs ADB PACKAGE scroll|tap ID');
}

function adb(...args) {
    return execFileSync(adbPath, args, { encoding: 'utf8', timeout: 10000 }).trim();
}

async function useTarget(url) {
    const socket = new WebSocket(url);
    let nextId = 0;
    async function call(method, params) {
        const id = ++nextId;
        const messages = on(socket, 'message', { signal: AbortSignal.timeout(10000) });
        try {
            socket.send(JSON.stringify({ id, method, params }));
            for await (const [message] of messages) {
                const reply = JSON.parse(message.data);
                if (reply.id !== id) continue;
                if (reply.error) throw new Error(`${method}: ${reply.error.message}`);
                return reply.result;
            }
        } finally {
            await messages.return();
        }
    }

    try {
        await once(socket, 'open', { signal: AbortSignal.timeout(5000) });
        const result = await call('Runtime.evaluate', {
            awaitPromise: true,
            returnByValue: true,
            expression: `(async () => {
                const control = document.getElementById(${JSON.stringify(resourceId)});
                if (document.readyState !== 'complete' || !control) return null;
                await document.fonts.ready;
                control.scrollIntoView({ block: 'center', behavior: 'instant' });
                await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
                const { left, top, width, height } = control.getBoundingClientRect();
                const x = left + width / 2;
                const y = top + height / 2;
                return control.contains(document.elementFromPoint(x, y)) ? { x, y } : null;
            })()`,
        });
        if (result.exceptionDetails) throw new Error('WebView control lookup failed');
        const point = result.result.value;
        if (!point) return false;
        if (action === 'tap') {
            await call('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [point] });
            await call('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
        }
        return true;
    } finally {
        socket.close();
    }
}

const pid = adb('shell', 'pidof', packageName);
if (!/^\d+$/.test(pid)) throw new Error(`Expected one running process for ${packageName}`);
const port = adb('forward', 'tcp:0', `localabstract:webview_devtools_remote_${pid}`);
try {
    const response = await fetch(`http://127.0.0.1:${port}/json/list`, { signal: AbortSignal.timeout(5000) });
    if (!response.ok) throw new Error(`Cannot list WebViews: HTTP ${response.status}`);
    const targets = await response.json();
    let found = false;
    for (const target of targets) {
        if (target.type === 'page' && target.webSocketDebuggerUrl && await useTarget(target.webSocketDebuggerUrl)) {
            found = true;
            break;
        }
    }
    if (!found) throw new Error(`No visible WebView control with ID ${resourceId}`);
    console.log(`WebView ${action}: ${resourceId}`);
} finally {
    adb('forward', '--remove', `tcp:${port}`);
}

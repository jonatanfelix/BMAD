import { useState, useEffect } from 'react'
import { Card, CardHeader, CardTitle, CardContent, CardDescription } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Switch } from "@/components/ui/switch"
import { Alert, AlertTitle, AlertDescription } from "@/components/ui/alert"

export function Settings() {
    const [config, setConfig] = useState<any | null>(null)
    const [loading, setLoading] = useState<boolean>(true)
    const [saving, setSaving] = useState<boolean>(false)
    const [message, setMessage] = useState<{ type: 'success' | 'error', text: string } | null>(null)

    const API_BASE = 'http://localhost:5000'

    useEffect(() => {
        fetch(`${API_BASE}/api/settings`)
            .then(res => res.json())
            .then(data => {
                setConfig(data)
                setLoading(false)
            })
            .catch(err => {
                console.error("Failed to load settings", err)
                setMessage({ type: 'error', text: 'Failed to load settings' })
                setLoading(false)
            })
    }, [])

    const handleSave = async () => {
        setSaving(true)
        setMessage(null)
        try {
            const res = await fetch(`${API_BASE}/api/settings`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify(config)
            })

            if (res.ok) {
                setMessage({ type: 'success', text: 'Settings saved successfully!' })
            } else {
                throw new Error('Failed to save')
            }
        } catch (err) {
            setMessage({ type: 'error', text: 'Error saving settings' })
        } finally {
            setSaving(false)
        }
    }

    const updateConfig = (section: string, key: string, value: any) => {
        setConfig((prev: any) => ({
            ...prev,
            [section]: {
                ...prev[section],
                [key]: value
            }
        }))
    }

    if (loading) return <div className="p-8 text-center text-muted-foreground">Loading settings...</div>

    return (
        <div className="space-y-6 max-w-4xl mx-auto">
            <div className="flex justify-between items-center mb-6">
                <h2 className="text-3xl font-bold tracking-tight">Settings</h2>
                <Button onClick={handleSave} disabled={saving}>
                    {saving ? 'Saving...' : 'Save Changes'}
                </Button>
            </div>

            {message && (
                <Alert variant={message.type === 'error' ? 'destructive' : 'default'} className={message.type === 'success' ? 'border-green-500 text-green-500' : ''}>
                    <AlertTitle>{message.type === 'success' ? 'Success' : 'Error'}</AlertTitle>
                    <AlertDescription>{message.text}</AlertDescription>
                </Alert>
            )}

            {/* Output Settings */}
            <Card>
                <CardHeader>
                    <CardTitle>Output & Processing</CardTitle>
                    <CardDescription>Control how clips are generated and cleaned up.</CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">

                    <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                        <div className="space-y-2">
                            <Label>Framing Mode Override</Label>
                            <Select
                                value={config?.output?.framing_mode || 'auto'}
                                onValueChange={(val: string) => updateConfig('output', 'framing_mode', val)}
                            >
                                <SelectTrigger><SelectValue placeholder="Select mode" /></SelectTrigger>
                                <SelectContent>
                                    <SelectItem value="auto">Auto (AI Decision)</SelectItem>
                                    <SelectItem value="FIT_BLUR">Fit Blur (Standard)</SelectItem>
                                    <SelectItem value="CROP_CENTER">Crop Center</SelectItem>
                                    <SelectItem value="FACE_TRACKING">Face Tracking (Experimental)</SelectItem>
                                </SelectContent>
                            </Select>
                            <p className="text-xs text-muted-foreground">Force a specific framing style or let AI decide.</p>
                        </div>

                    </div>

                    <div className="grid grid-cols-1 md:grid-cols-2 gap-6 mt-6 pt-6 border-t">
                        <div className="flex items-center space-x-4 border p-4 rounded-md h-full">
                            <Switch
                                id="require-approval"
                                checked={config?.settings?.require_approval || false}
                                onCheckedChange={(checked: boolean) => updateConfig('settings', 'require_approval', checked)}
                            />
                            <div className="space-y-1">
                                <Label htmlFor="require-approval">Require Approval</Label>
                                <p className="text-xs text-muted-foreground">
                                    Pause after render for manual review.
                                </p>
                            </div>
                        </div>

                        <div className="flex items-center space-x-4 border p-4 rounded-md h-full">
                            <Switch
                                id="cleanup"
                                checked={config?.output?.cleanup_enabled || false}
                                onCheckedChange={(checked: boolean) => updateConfig('output', 'cleanup_enabled', checked)}
                            />
                            <div className="space-y-1">
                                <Label htmlFor="cleanup">Cleanup Files</Label>
                                <p className="text-xs text-muted-foreground">
                                    Auto-delete raw audio/transcripts.
                                </p>
                            </div>
                        </div>

                        <div className="flex items-center space-x-4 border p-4 rounded-md h-full">
                            <Switch
                                id="smart-v2"
                                checked={config?.smart_v2?.enabled || false}
                                onCheckedChange={(checked: boolean) => updateConfig('smart_v2', 'enabled', checked)}
                            />
                            <div className="space-y-1">
                                <Label htmlFor="smart-v2">Smart Pipeline V2</Label>
                                <p className="text-xs text-muted-foreground">
                                    Use the new text-first architecture with SAP logic.
                                </p>
                            </div>
                        </div>
                    </div>
                </CardContent>
            </Card>


            {/* YouTube Settings */}
            <Card>
                <CardHeader>
                    <CardTitle>YouTube Integration</CardTitle>
                    <CardDescription>Configure auto-upload and SEO settings.</CardDescription>
                </CardHeader>
                <CardContent className="space-y-6">

                    <div className="flex items-center space-x-4 mb-4">
                        <Switch
                            id="yt-enabled"
                            checked={config?.youtube?.enabled || false}
                            onCheckedChange={(checked: boolean) => updateConfig('youtube', 'enabled', checked)}
                        />
                        <Label htmlFor="yt-enabled">Enable YouTube Uploads</Label>
                    </div>

                    {/* Step 1: Client Secret */}
                    <div className="space-y-2 border p-4 rounded bg-muted/20">
                        <div className="flex justify-between items-center">
                            <Label className="text-base font-semibold">1. App Credentials (Client Secret)</Label>
                            {config?.youtube?.client_secret_path ?
                                <span className="text-xs bg-green-100 text-green-800 px-2 py-1 rounded">✅ Configured</span> :
                                <span className="text-xs bg-red-100 text-red-800 px-2 py-1 rounded">❌ Missing</span>
                            }
                        </div>
                        <p className="text-sm text-muted-foreground">
                            Upload your <code>client_secret.json</code> file from Google Cloud Console. This is required once for the app.
                        </p>

                        {!config?.youtube?.client_secret_path && (
                            <div className="flex gap-4 items-end mt-2">
                                <div className="space-y-2 flex-1">
                                    <Input id="upload-secret" type="file" accept=".json" />
                                </div>
                                <Button size="sm" onClick={async () => {
                                    const fileInput = document.getElementById('upload-secret') as HTMLInputElement;
                                    if (!fileInput.files?.length) return alert("Select file");

                                    const formData = new FormData();
                                    formData.append('file', fileInput.files[0]);

                                    setSaving(true);
                                    try {
                                        const res = await fetch('/api/settings/upload-client-secret', { method: 'POST', body: formData });
                                        if (res.ok) {
                                            alert("Client Secret uploaded!");
                                            window.location.reload();
                                        } else {
                                            const d = await res.json();
                                            alert("Error: " + d.error);
                                        }
                                    } finally { setSaving(false); }
                                }}>Upload Secret</Button>
                            </div>
                        )}
                    </div>

                    {/* Step 2: Profiles */}
                    <div className="space-y-4 mt-6 border-t pt-6">
                        <Label className="text-lg">2. Manage Profiles</Label>

                        <div className="bg-muted p-4 rounded-md space-y-2">
                            <Label>Active Profiles</Label>
                            <div className="grid gap-2">
                                {Object.keys(config?.youtube?.profiles || {}).length === 0 && (
                                    <div className="text-sm text-muted-foreground italic">No profiles connected.</div>
                                )}
                                {Object.keys(config?.youtube?.profiles || {}).map(p => (
                                    <div key={p} className="flex justify-between items-center bg-background p-2 rounded border">
                                        <div className="flex items-center gap-2">
                                            <span className="font-bold">{p}</span>
                                        </div>
                                        <div className="flex items-center gap-2">
                                            <Button
                                                size="sm"
                                                variant="outline"
                                                onClick={async () => {
                                                    const btn = document.getElementById(`btn-test-${p}`) as HTMLButtonElement;
                                                    if (btn) btn.innerText = "Testing...";
                                                    try {
                                                        const res = await fetch('/api/settings/verify-profile', {
                                                            method: 'POST',
                                                            headers: { 'Content-Type': 'application/json' },
                                                            body: JSON.stringify({ profile: p })
                                                        });
                                                        const data = await res.json();
                                                        if (res.ok && data.success) alert(`✅ Connected!\n${data.channel}`);
                                                        else alert(`❌ Error: ${data.error}`);
                                                    } finally { if (btn) btn.innerText = "Test Connection"; }
                                                }}
                                                id={`btn-test-${p}`}
                                            >
                                                Test Connection
                                            </Button>
                                            <Button
                                                size="sm"
                                                variant="destructive"
                                                onClick={async () => {
                                                    if (!confirm(`Are you sure you want to delete profile '${p}'? This cannot be undone.`)) return;

                                                    try {
                                                        const res = await fetch('/api/settings/delete-profile', {
                                                            method: 'POST',
                                                            headers: { 'Content-Type': 'application/json' },
                                                            body: JSON.stringify({ profile: p })
                                                        });
                                                        if (res.ok) {
                                                            alert("Profile deleted.");
                                                            window.location.reload();
                                                        } else {
                                                            const data = await res.json();
                                                            alert("Error: " + data.error);
                                                        }
                                                    } catch (e) {
                                                        alert("Delete failed");
                                                    }
                                                }}
                                            >
                                                🗑️
                                            </Button>
                                        </div>
                                    </div>
                                ))}
                            </div>
                        </div>

                        <div className="space-y-4 pt-4 border-t">
                            <Label className="text-lg">Add New Profile</Label>
                            <div className="bg-muted/30 p-4 rounded-md border space-y-4">
                                <div className="space-y-2">
                                    <Label htmlFor="new-connect-name">Profile Name (e.g. ChannelName)</Label>
                                    <Input placeholder="e.g. DailyShorts" id="new-connect-name" />
                                </div>

                                <div className="space-y-2">
                                    <div className="flex items-center space-x-2">
                                        <Switch id="use-custom-secret" onCheckedChange={(c) => {
                                            const el = document.getElementById('custom-secret-input');
                                            if (el) el.style.display = c ? 'block' : 'none';
                                        }} />
                                        <Label htmlFor="use-custom-secret" className="font-normal cursor-pointer">
                                            Use separate Client Secret? (Optional)
                                        </Label>
                                    </div>
                                    <p className="text-[10px] text-muted-foreground ml-10">
                                        Check this if you want this account to have its own API quota (separate 6 videos/day).
                                    </p>

                                    <div id="custom-secret-input" className="hidden pl-10 pt-2 space-y-2">
                                        <Label className="text-xs">Upload <code>client_secret.json</code> for this profile:</Label>
                                        <Input type="file" id="new-connect-file" accept=".json" />
                                    </div>
                                </div>

                                <Button className="w-full sm:w-auto" onClick={async () => {
                                    const nameInput = document.getElementById('new-connect-name') as HTMLInputElement;
                                    const name = nameInput.value;
                                    if (!name) return alert("Enter a profile name");

                                    // Check if custom secret is used
                                    let customSecretPath = null;
                                    // const useSecret = ... (Unused)
                                    // Fallback if direct switch access is tricky, use the hidden div display
                                    const secretContainer = document.getElementById('custom-secret-input');
                                    const isVisible = secretContainer && secretContainer.style.display !== 'none';

                                    if (isVisible) {
                                        const fileInput = document.getElementById('new-connect-file') as HTMLInputElement;
                                        if (!fileInput.files?.length) return alert("Please upload the Client Secret file");

                                        // Upload first
                                        const formData = new FormData();
                                        formData.append('file', fileInput.files[0]);

                                        setSaving(true);
                                        try {
                                            const res = await fetch('/api/settings/upload-profile-secret', { method: 'POST', body: formData });
                                            const d = await res.json();
                                            if (!res.ok) throw new Error(d.error);
                                            customSecretPath = d.path;
                                        } catch (e: any) {
                                            setSaving(false);
                                            return alert("Failed to upload secret: " + e.message);
                                        }
                                    }

                                    if (!confirm("This will open your browser to login with Google. Configure the correct account then come back.")) {
                                        setSaving(false);
                                        return;
                                    }

                                    setSaving(true);
                                    try {
                                        const payload: any = { profile: name };
                                        if (customSecretPath) payload.custom_secret_path = customSecretPath;

                                        const res = await fetch('/api/settings/connect-profile', {
                                            method: 'POST',
                                            headers: { 'Content-Type': 'application/json' },
                                            body: JSON.stringify(payload)
                                        });
                                        const d = await res.json();
                                        if (res.ok && d.success) {
                                            alert("✅ Profile Connected Successfully!");
                                            window.location.reload();
                                        } else {
                                            alert("❌ Connection Failed: " + d.error);
                                        }
                                    } catch (e) {
                                        alert("Connection Error. Check console.");
                                    } finally { setSaving(false); }
                                }}>
                                    Connect Account (Opens Browser)
                                </Button>
                            </div>
                            <p className="text-xs text-muted-foreground mt-1 text-center sm:text-left">
                                Ensure you log into the correct Google Account in the browser popup.
                            </p>
                        </div>

                        {/* Advanced / Manual Import */}
                        <details className="mt-4 pt-4 border-t border-dashed">
                            <summary className="text-sm cursor-pointer text-blue-500 hover:underline">Advanced: Import existing Token manually</summary>
                            <div className="space-y-4 pt-4">
                                <Label>Import Token JSON</Label>
                                <div className="flex gap-4 items-end bg-accent/5 p-4 rounded-md border">
                                    <div className="space-y-2 flex-1">
                                        <Label htmlFor="import-name">New Profile Name</Label>
                                        <Input id="import-name" placeholder="e.g. user_backup" />
                                    </div>
                                    <div className="space-y-2 flex-1">
                                        <Label htmlFor="import-file">Token File (credentials.json)</Label>
                                        <Input id="import-file" type="file" accept=".json" className="cursor-pointer" />
                                    </div>
                                    <Button onClick={async () => {
                                        const nameInput = document.getElementById('import-name') as HTMLInputElement;
                                        const fileInput = document.getElementById('import-file') as HTMLInputElement;

                                        if (!nameInput.value || !fileInput.files?.length) {
                                            alert("Please provide both a profile name and a JSON file.");
                                            return;
                                        }

                                        const formData = new FormData();
                                        formData.append('name', nameInput.value);
                                        formData.append('file', fileInput.files[0]);

                                        setSaving(true);
                                        try {
                                            const res = await fetch('/api/settings/import-profile', {
                                                method: 'POST',
                                                body: formData
                                            });
                                            const data = await res.json();
                                            if (res.ok) {
                                                setMessage({ type: 'success', text: `Profile '${nameInput.value}' imported successfully!` });
                                                setTimeout(() => window.location.reload(), 1500);
                                            } else {
                                                alert("Error: " + data.error);
                                            }
                                        } catch (e) {
                                            alert("Upload failed");
                                        } finally {
                                            setSaving(false);
                                        }
                                    }}>
                                        Import
                                    </Button>
                                </div>
                            </div>
                        </details>
                    </div>

                    <div className="grid grid-cols-1 md:grid-cols-2 gap-6 mt-6 border-t pt-6">
                        <div className="space-y-2">
                            <Label>Privacy Status</Label>
                            <Select
                                value={config?.youtube?.privacy_status || 'private'}
                                onValueChange={(val: string) => updateConfig('youtube', 'privacy_status', val)}
                            >
                                <SelectTrigger><SelectValue /></SelectTrigger>
                                <SelectContent>
                                    <SelectItem value="private">Private</SelectItem>
                                    <SelectItem value="unlisted">Unlisted</SelectItem>
                                    <SelectItem value="public">Public</SelectItem>
                                </SelectContent>
                            </Select>
                        </div>

                        <div className="space-y-2">
                            <Label>Auto Tags (comma separated)</Label>
                            <Input
                                value={Array.isArray(config?.youtube?.auto_tags) ? config.youtube.auto_tags.join(', ') : ''}
                                onChange={(e) => {
                                    const val = e.target.value.split(',').map((t: string) => t.trim()).filter(Boolean)
                                    updateConfig('youtube', 'auto_tags', val)
                                }}
                                placeholder="#shorts, #viral"
                            />
                        </div>
                    </div>
                </CardContent>
            </Card>

            {/* Raw Config Dump (Debug) */}
            <details className="text-xs text-muted-foreground">
                <summary>Raw Configuration</summary>
                <pre className="mt-2 p-2 bg-black/20 rounded overflow-auto">
                    {JSON.stringify(config, null, 2)}
                </pre>
            </details>
        </div >
    )
}

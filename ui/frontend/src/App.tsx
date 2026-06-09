import { useState, useEffect } from 'react'
import { io } from 'socket.io-client'
import { Activity, Clock, Play, ListVideo, Trash2, Github, AlertTriangle, Settings as SettingsIcon } from 'lucide-react'
import { Settings } from './components/Settings'
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Badge } from "@/components/ui/badge"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"

// Connect to backend
const API_BASE = 'http://localhost:5000'
const socket = io(API_BASE, {
  transports: ['websocket', 'polling']
})

function App() {
  const [isConnected, setIsConnected] = useState(false)
  const [url, setUrl] = useState('')
  const [provider, setProvider] = useState('gemini_cli')
  const [niche, setNiche] = useState('auto')
  const [skipSubs, setSkipSubs] = useState(false)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [submitStatus, setSubmitStatus] = useState<{ type: 'success' | 'error', msg: string } | null>(null)

  // Dashboard Data
  const [activeJob, setActiveJob] = useState<any>(null)
  const [queue, setQueue] = useState<any[]>([])
  const [history, setHistory] = useState<any[]>([])
  const [pendingJobs, setPendingJobs] = useState<any[]>([])
  const [logs, setLogs] = useState<string>("") // Embedded logs
  const [view, setView] = useState<'dashboard' | 'settings'>('dashboard')

  // Fetch initial data
  const fetchData = async () => {
    try {
      const res = await fetch(`${API_BASE}/api/status`)
      const data = await res.json()
      setQueue(data.queue || [])
      setHistory(data.history || [])
      setPendingJobs(data.pending || [])
      if (data.running && data.running.length > 0) {
        setActiveJob(data.running[0])
      } else {
        setActiveJob(null) // Only clear if server says so
      }
    } catch (e) {
      console.error("Fetch error", e)
    }
  }

  useEffect(() => {
    // Initial fetch
    fetchData()
    const pollTimer = setInterval(fetchData, 5000) // Poll fallback

    // Socket listeners
    socket.on('connect', () => setIsConnected(true))
    socket.on('disconnect', () => setIsConnected(false))

    socket.on('job_state', (data) => {
      console.log('Socket: job_state', data)
      if (data.status === 'RUNNING') {
        setActiveJob(data)
        // If new job started or job changed, clear logs
        setLogs(prev => data.job_id !== (activeJob?.job_id) ? "" : prev)
      } else if (data.status === 'COMPLETED' || data.status === 'FAILED') {
        setActiveJob(null)
        setLogs("") // Clear logs on finish
        fetchData() // Refresh history
      } else if (data.status === 'WAITING_APPROVAL') {
        fetchData()
      }
    })

    socket.on('worker_progress', (data) => {
      // console.log('Progress', data)
      if (activeJob && activeJob.job_id === data.job_id) {
        setActiveJob((prev: any) => ({ ...prev, ...data }))
      } else {
        setActiveJob(data)
      }
    })

    socket.on('worker_state', (data) => {
      console.log('Worker State', data)
      if (data.status === 'RUNNING') {
        setActiveJob(data)
      } else {
        fetchData()
      }
    })

    socket.on('log', (data: any) => {
      // Direct append if matches active job
      if (activeJob && data.job_id === activeJob.job_id) {
        const message = typeof data === 'string' ? data : (data.message || JSON.stringify(data))
        setLogs(prev => prev + "\n" + message)
      }
    })

    return () => {
      clearInterval(pollTimer)
      socket.off('connect')
      socket.off('disconnect')
      socket.off('job_state')
      socket.off('worker_progress')
      socket.off('worker_state')
      socket.off('log')
    }
  }, [activeJob])

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setIsSubmitting(true)
    setSubmitStatus(null)
    setLogs("") // Clear logs on new submit

    try {
      const res = await fetch(`${API_BASE}/submit`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url, provider, niche, skip_subs: skipSubs })
      })
      const data = await res.json()

      if (res.ok) {
        setSubmitStatus({ type: 'success', msg: `Job submitted! ID: ${data.job_id}` })
        setUrl('')
        fetchData()
      } else {
        setSubmitStatus({ type: 'error', msg: data.error || 'Submission failed' })
      }
    } catch (err) {
      setSubmitStatus({ type: 'error', msg: 'Network error' })
    } finally {
      setIsSubmitting(false)
    }
  }

  const handleClearQueue = async () => {
    if (confirm("Are you sure you want to clear the entire queue?")) {
      try {
        await fetch(`${API_BASE}/api/queue`, { method: 'DELETE' })
        setQueue([]) // Optimistic clear
        alert("Queue Cleared!")
      } catch (e) {
        alert("Failed to clear queue")
      }
    }
  }

  const handleCancel = async (jobId: string) => {
    if (confirm("Are you sure you want to CANCEL this job?")) {
      try {
        await fetch(`${API_BASE}/api/cancel/${jobId}`, { method: 'POST' })
        // Optimistic update handled by socket
      } catch (e) {
        alert("Failed to cancel job")
      }
    }
  }

  const handleApprove = async (jobId: string, clips: number[] | null = null) => {
    try {
      await fetch(`${API_BASE}/api/jobs/${jobId}/approve`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ approved_clips: clips })
      })
      fetchData()
    } catch (e) {
      alert("Action failed")
    }
  }

  return (
    <div className="min-h-screen bg-background text-foreground font-sans selection:bg-primary/20">
      {/* Header */}
      <header className="sticky top-0 z-40 w-full border-b bg-background/95 backdrop-blur supports-[backdrop-filter]:bg-background/60">
        <div className="container flex h-14 items-center gap-4 px-4 m-auto max-w-6xl">
          <div className="flex items-center gap-2 font-bold text-lg">
            <div className="h-8 w-8 rounded-lg bg-primary/10 flex items-center justify-center text-primary">
              <Play className="h-4 w-4 fill-current" />
            </div>
            BMAD Dashboard
          </div>

          <div className="ml-auto flex items-center gap-2">
            <Badge variant={isConnected ? "default" : "destructive"} className="gap-1">
              <Activity className="h-3 w-3" />
              {isConnected ? 'Online' : 'Disconnected'}
            </Badge>
            <Button
              variant="outline"
              size="sm"
              onClick={() => setView(view === 'dashboard' ? 'settings' : 'dashboard')}
              className="ml-auto"
            >
              <SettingsIcon className="w-4 h-4 mr-2" />
              {view === 'dashboard' ? 'Settings' : 'Back'}
            </Button>
            <Button variant="ghost" size="icon" asChild>
              <a href="https://github.com/jonatan/autoclip" target="_blank">
                <Github className="h-4 w-4" />
              </a>
            </Button>
          </div>
        </div>
      </header>

      <main className="container grid gap-6 px-4 py-8 m-auto max-w-6xl">
        {view === 'settings' ? (
          <Settings />
        ) : (
          <>
            {/* Submit Section */}
            <Card>
              <CardHeader>
                <CardTitle>🚀 New Job</CardTitle>
              </CardHeader>
              <CardContent>
                <form onSubmit={handleSubmit} className="flex gap-4">
                  <Input
                    placeholder="Paste YouTube URL..."
                    value={url}
                    onChange={(e) => setUrl(e.target.value)}
                    required
                    className="flex-1"
                  />
                  <Select value={provider} onValueChange={setProvider}>
                    <SelectTrigger className="w-[180px]">
                      <SelectValue placeholder="AI Provider" />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="gemini_cli">Gemini CLI (Flash 2.5)</SelectItem>
                      <SelectItem value="groq">Groq (Llama 3)</SelectItem>
                      <SelectItem value="local">Local (Free)</SelectItem>
                    </SelectContent>
                  </Select>

                  <Select value={niche} onValueChange={setNiche}>
                    <SelectTrigger className="w-[180px]">
                      <SelectValue placeholder="Niche" />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="auto">Auto Detect</SelectItem>
                      <SelectItem value="podcast">Podcast</SelectItem>
                      <SelectItem value="comedy">Comedy</SelectItem>
                      <SelectItem value="educational">Educational</SelectItem>
                      <SelectItem value="motivational">Motivational</SelectItem>
                      <SelectItem value="storytelling">Storytelling</SelectItem>
                      <SelectItem value="tutorial">Tutorial</SelectItem>
                      <SelectItem value="default">General</SelectItem>
                    </SelectContent>
                  </Select>
                  <div className="flex items-center space-x-2 border p-2 rounded-md bg-muted/20">
                    <input
                      type="checkbox"
                      id="skipSubs"
                      checked={skipSubs}
                      onChange={(e) => setSkipSubs(e.target.checked)}
                      className="h-4 w-4"
                    />
                    <label htmlFor="skipSubs" className="text-sm cursor-pointer select-none font-medium text-muted-foreground">
                      Skip Subs
                      <span className="block text-[10px] font-normal opacity-70">Use if video has hard subs</span>
                    </label>
                  </div>
                  <Button type="submit" disabled={isSubmitting}>
                    {isSubmitting ? 'Submitting...' : 'Submit'}
                  </Button>
                </form>
                {submitStatus && (
                  <div className={`mt-4 text-sm ${submitStatus.type === 'success' ? 'text-green-500' : 'text-red-500'}`}>
                    {submitStatus.msg}
                  </div>
                )}
              </CardContent>
            </Card>

            {/* Pending Approvals */}
            {pendingJobs.length > 0 && (
              <Alert className="border-yellow-500/50 bg-yellow-500/10">
                <AlertTriangle className="h-4 w-4 !text-yellow-600" />
                <AlertTitle className="text-yellow-600 font-semibold">Action Required</AlertTitle>
                <AlertDescription className="text-yellow-600/90">
                  There are {pendingJobs.length} jobs waiting for manual approval.
                  <div className="mt-2 flex gap-2">
                    {pendingJobs.map(job => (
                      <Button key={job.job_id} size="sm" variant="outline" className="border-yellow-600 text-yellow-600 hover:bg-yellow-100"
                        onClick={() => handleApprove(job.job_id)}
                      >
                        Approve Job {job.job_id.slice(-4)} (Auto)
                      </Button>
                    ))}
                  </div>
                </AlertDescription>
              </Alert>
            )}

            <div className="grid gap-6 md:grid-cols-2 lg:grid-cols-3">
              {/* Active Job Column */}
              <div className="lg:col-span-2 space-y-6">
                <div className="flex items-center gap-2 font-semibold text-lg">
                  <Activity className="h-5 w-5 text-primary" /> Active Job
                </div>

                <Card className="min-h-[300px] flex flex-col">
                  {activeJob ? (
                    <div className="p-6 space-y-4 flex flex-col h-full">
                      <div className="flex justify-between items-start">
                        <div>
                          <h3 className="font-semibold text-lg leading-tight">{activeJob.url || 'Processing...'}</h3>
                          <p className="text-sm text-muted-foreground mt-1">ID: {activeJob.job_id}</p>
                        </div>
                        <div className="flex items-center gap-2">
                          {activeJob.is_v2 && (
                            <Badge variant="default" className="bg-blue-500 hover:bg-blue-600 text-white">
                              Smart V2
                            </Badge>
                          )}
                          <Badge variant="outline" className="animate-pulse bg-primary/10 text-primary border-primary/20">
                            {activeJob.status === 'CANCELLING' ? 'STOPPING...' : (activeJob.stage || 'RUNNING')}
                          </Badge>
                          <Button
                            size="sm"
                            variant="destructive"
                            className="h-6 text-xs"
                            onClick={() => handleCancel(activeJob.job_id)}
                            disabled={activeJob.status === 'CANCELLING'}
                          >
                            Cancel
                          </Button>
                        </div>
                      </div>

                      <div className="space-y-2">
                        <div className="flex justify-between text-sm">
                          <span>Progress</span>
                          <span>{Math.round(activeJob.progress || 0)}%</span>
                        </div>
                        <div className="h-2 w-full bg-secondary rounded-full overflow-hidden">
                          <div
                            className={`h-full transition-all duration-500 ease-out ${activeJob.status === 'CANCELLING' ? 'bg-red-500' : 'bg-primary'}`}
                            style={{ width: `${Math.max(5, activeJob.progress || 0)}%` }}
                          />
                        </div>
                      </div>

                      {/* EMBEDDED LOGS */}
                      <div className="mt-4 flex-1 flex flex-col">
                        <div className="text-xs font-semibold text-muted-foreground mb-2 flex items-center gap-2">
                          <ListVideo className="h-3 w-3" /> Live Logs
                        </div>
                        <ScrollArea className="flex-1 h-[200px] bg-black/5 rounded-md border p-3 font-mono text-xs">
                          {logs ? (
                            <pre className="whitespace-pre-wrap leading-relaxed">{logs}</pre>
                          ) : (
                            <div className="text-muted-foreground italic opacity-50">Waiting for logs...</div>
                          )}
                        </ScrollArea>
                      </div>

                    </div>
                  ) : (
                    <div className="text-center p-8 text-muted-foreground h-full flex flex-col items-center justify-center">
                      <div className="inline-flex h-12 w-12 items-center justify-center rounded-full bg-muted mb-4">
                        <Clock className="h-6 w-6 opacity-50" />
                      </div>
                      <div>No Active Job</div>
                      <div className="text-sm opacity-60 mt-1">The worker is idle. Submit a URL to get started.</div>
                    </div>
                  )}
                </Card>

                <div className="flex items-center gap-2 font-semibold text-lg mt-8">
                  <Clock className="h-5 w-5 text-muted-foreground" /> Recent History
                </div>
                <Card>
                  <ScrollArea className="h-[400px]">
                    <div className="divide-y divide-border">
                      {history.length === 0 ? (
                        <div className="p-8 text-center text-muted-foreground text-sm">No history yet</div>
                      ) : (
                        history.map((item, i) => (
                          <div key={i} className="p-4 hover:bg-muted/30 transition-colors flex gap-4 items-start group">
                            <div className={`mt-1 h-2 w-2 rounded-full shrink-0 ${item.status === 'COMPLETED' ? 'bg-green-500 ' : item.status === 'CANCELLED' ? 'bg-yellow-500' : 'bg-red-500'}`} />
                            <div className="flex-1 space-y-1 overflow-hidden">
                              <div className="font-medium truncate">{item.title || item.url}</div>
                              <div className="text-xs text-muted-foreground flex gap-2 items-center">
                                <span>{item.timestamp || 'Unknown Date'}</span>
                                <span>•</span>
                                <span>{item.status}</span>
                              </div>
                            </div>
                            <div className="flex gap-2 opacity-0 group-hover:opacity-100 transition-opacity">
                              {item.status === 'COMPLETED' && (
                                <Button variant="ghost" size="icon" className="h-8 w-8" asChild>
                                  <a href={`/output/${item.job_id}/final.mp4`} target="_blank">
                                    <Play className="h-4 w-4" />
                                  </a>
                                </Button>
                              )}
                            </div>
                          </div>
                        ))
                      )}
                    </div>
                  </ScrollArea>
                </Card>

              </div>

              {/* Sidebar Column (Queue) */}
              <div className="space-y-6">
                <div className="flex items-center gap-2 font-semibold text-lg">
                  <ListVideo className="h-5 w-5 text-muted-foreground" /> Queue
                </div>

                <Card className="flex flex-col h-full max-h-[600px]">
                  <div className="p-3 border-b flex justify-between items-center bg-muted/40">
                    <div className="text-xs font-medium text-muted-foreground uppercase tracking-wider">
                      Pending ({queue.length})
                    </div>
                    {queue.length > 0 && (
                      <Button
                        variant="ghost"
                        size="sm"
                        className="h-7 text-xs text-destructive hover:bg-destructive/10 hover:text-destructive px-2 gap-1"
                        onClick={handleClearQueue}
                      >
                        <Trash2 className="h-3 w-3" /> Clear
                      </Button>
                    )}
                  </div>

                  <ScrollArea className="flex-1">
                    {queue.length === 0 ? (
                      <div className="p-8 text-center text-muted-foreground text-sm flex flex-col items-center gap-2">
                        <div className="h-8 w-8 rounded-full bg-muted flex items-center justify-center">
                          <ListVideo className="h-4 w-4 opacity-50" />
                        </div>
                        Empty Queue
                      </div>
                    ) : (
                      <div className="divide-y divide-border">
                        {queue.map((item, i) => (
                          <div key={i} className="p-3 text-sm hover:bg-muted/20 transition-colors group">
                            <div className="font-medium truncate leading-snug mb-1" title={item.url}>
                              {item.url}
                            </div>
                            <div className="flex items-center justify-between text-xs text-muted-foreground">
                              <Badge variant="secondary" className="text-[10px] h-5 px-1.5 font-normal">
                                {item.options?.provider || 'default'}
                              </Badge>
                              <div className="flex items-center gap-2">
                                <span className="opacity-75">#{i + 1}</span>
                                {/* Add Individual Cancel for Queued Items */}
                                {item.options?.id && (
                                  <Button
                                    size="icon"
                                    variant="ghost"
                                    className="h-5 w-5 text-destructive opacity-0 group-hover:opacity-100"
                                    title="Remove"
                                    onClick={() => handleCancel(item.options.id)}
                                  >
                                    <Trash2 className="h-3 w-3" />
                                  </Button>
                                )}
                              </div>
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </ScrollArea>
                </Card>
              </div>
            </div>

          </>
        )}
      </main>
    </div>
  )
}

export default App

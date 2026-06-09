# Dokumentasi Lengkap Gemini CLI

## Daftar Isi

- [Pengenalan](#pengenalan)
- [Spesifikasi Sistem](#spesifikasi-sistem)
- [Instalasi](#instalasi)
- [Autentikasi](#autentikasi)
- [Konfigurasi](#konfigurasi)
- [Penggunaan Dasar](#penggunaan-dasar)
- [Perintah CLI](#perintah-cli)
- [Model Selection](#model-selection)
- [Tools dan API](#tools-dan-api)
- [Extensions](#extensions)
- [MCP Servers](#mcp-servers)
- [Fitur Advanced](#fitur-advanced)
- [Release Channels](#release-channels)

---

## Pengenalan

**Gemini CLI** adalah agen AI open-source yang membawa kekuatan model Gemini langsung ke terminal Anda. Dirancang sebagai terminal-first tool yang extensible dan powerful untuk developers, engineers, SRE, dan berbagai use case lainnya.

### Fitur Utama

- **Integrasi lokal penuh**: Membaca dan mengedit file, eksekusi shell commands, dan pencarian web
- **Konteks proyek persisten**: Menggunakan file `GEMINI.md` untuk menyimpan konteks proyek
- **Extensible**: Mendukung extensions dan MCP (Model Context Protocol) servers
- **ReAct Loop**: Menggunakan pola Reason + Act untuk memanggil tools secara intelligent
- **Multi-tools**: File system tools, shell execution, web fetch, dan MCP integration

### Arsitektur

Gemini CLI terdiri dari dua komponen utama:

1. **`packages/cli`**: Frontend aplikasi untuk interaksi user dengan model dan tools
2. **`packages/core`**: Server lokal yang menangani komunikasi dengan Gemini API dan mengelola tools

---

## Spesifikasi Sistem

### Operating System

- **macOS**: 15+
- **Windows**: 11 24H2+
- **Ubuntu**: 20.04+

### Hardware

**Casual Usage** (sesi pendek, task umum):
- RAM: 4GB+

**Power Usage** (sesi panjang, codebase besar, deep context):
- RAM: 16GB+

### Runtime & Dependencies

- **Node.js**: 20.0.0+
- **Shell**: Bash atau Zsh
- **Internet**: Koneksi internet diperlukan
- **Lokasi**: Gemini Code Assist supported locations

### Pre-installed Environments

Gemini CLI sudah ter-install di:
- **Google Cloud Shell**
- **Google Cloud Workstations**

---

## Instalasi

### 1. Install Global dengan npm (Recommended)

```bash
npm install -g @google/gemini-cli
```

### 2. Install dengan Homebrew (macOS/Linux)

```bash
brew install gemini-cli
```

### 3. Install dengan MacPorts (macOS)

```bash
sudo port install gemini-cli
```

### 4. Install dengan Anaconda (Restricted Environments)

```bash
conda install -c conda-forge gemini-cli
```

### Metode Instalasi Advanced

#### A. Run Instantly dengan npx (Tanpa Instalasi Permanent)

```bash
npx @google/gemini-cli
```

Atau test fitur dari main branch GitHub:

```bash
npx github:google-gemini/gemini-cli
```

#### B. Run dalam Sandbox (Docker/Podman)

**Langsung dari registry:**

```bash
docker run -it gcr.io/gemini-cli/sandbox
```

**Menggunakan flag `--sandbox`:**

```bash
gemini --sandbox
```

#### C. Run dari Source (Untuk Contributors)

**Development mode (hot-reload):**

```bash
git clone https://github.com/google-gemini/gemini-cli.git
cd gemini-cli
npm install
npm run dev
```

**Production-like mode (linked package):**

```bash
npm run build
npm link
gemini
```

---

## Autentikasi

### Pilih Metode Autentikasi

| User Type / Scenario | Metode Recommended | Google Cloud Project Required |
|---------------------|-------------------|-------------------------------|
| Individual Google accounts | Login with Google | No (dengan exceptions) |
| Organization users (company/school/Workspace) | Login with Google | Yes |
| AI Studio user dengan Gemini API key | Use Gemini API Key | No |
| Google Cloud Vertex AI user | Vertex AI | Yes |
| Headless mode | Use Gemini API Key atau Vertex AI | Tergantung metode |

### 1. Login dengan Google (Recommended)

**Langkah-langkah:**

```bash
# Jalankan Gemini CLI
gemini

# Saat ditanya autentikasi, pilih:
# 1. Login with Google

# Ikuti instruksi di browser
# Credentials akan di-cache untuk sesi berikutnya
```

**Kapan perlu Google Cloud Project:**

Anda perlu set Google Cloud project jika:
- Menggunakan company, school, atau Google Workspace account
- Menggunakan Gemini Code Assist license dari Google Developer Program
- Menggunakan license dari Gemini Code Assist subscription

**Set Google Cloud Project:**

```bash
# Set environment variable
export GOOGLE_CLOUD_PROJECT="your-project-id"
# atau
export GOOGLE_CLOUD_PROJECT_ID="your-project-id"
```

### 2. Use Gemini API Key

**Langkah-langkah:**

```bash
# 1. Dapatkan API key dari Google AI Studio
#    https://aistudio.google.com/app/apikey

# 2. Set environment variable
export GEMINI_API_KEY="your-api-key-here"

# 3. Jalankan CLI
gemini

# 4. Pilih: Use Gemini API key
```

**⚠️ Warning**: Treat API keys sebagai credentials sensitif. Jangan commit ke Git atau share ke publik.

### 3. Use Vertex AI

Vertex AI memiliki 3 opsi autentikasi:

#### A. Application Default Credentials (ADC) dengan gcloud

```bash
# Unset API keys jika ada
unset GOOGLE_API_KEY
unset GEMINI_API_KEY

# Set project dan location
export GOOGLE_CLOUD_PROJECT="your-project-id"
export GOOGLE_CLOUD_LOCATION="us-central1"

# Login dengan gcloud
gcloud auth application-default login

# Jalankan CLI
gemini

# Pilih: Vertex AI
```

#### B. Service Account JSON Key

```bash
# 1. Create service account dan download JSON key
# 2. Assign role "Vertex AI User" ke service account

# Set credentials path
export GOOGLE_APPLICATION_CREDENTIALS="/path/to/service-account-key.json"
export GOOGLE_CLOUD_PROJECT="your-project-id"
export GOOGLE_CLOUD_LOCATION="us-central1"

# Jalankan CLI
gemini

# Pilih: Vertex AI
```

#### C. Google Cloud API Key

```bash
# Set API key
export GOOGLE_API_KEY="your-google-cloud-api-key"
export GOOGLE_CLOUD_PROJECT="your-project-id"
export GOOGLE_CLOUD_LOCATION="us-central1"

# Jalankan CLI
gemini

# Pilih: Vertex AI
```

### Persisting Environment Variables

#### Metode 1: Shell Configuration File

```bash
# Edit ~/.bashrc, ~/.zshrc, atau ~/.profile
nano ~/.bashrc

# Tambahkan:
export GEMINI_API_KEY="your-key"
export GOOGLE_CLOUD_PROJECT="your-project"

# Reload shell
source ~/.bashrc
```

**⚠️ Warning**: Process yang di-launch dari shell dapat membaca environment variables.

#### Metode 2: .env File (Recommended)

```bash
# Buat .env file di:
# - Project directory: ./.gemini/.env
# - Home directory: ~/.gemini/.env atau ~/.env

# Format .env:
GEMINI_API_KEY=your-key-here
GOOGLE_CLOUD_PROJECT=your-project-id
GOOGLE_CLOUD_LOCATION=us-central1
```

Gemini CLI secara otomatis memuat `.env` file dari lokasi:
1. Current directory (naik ke parent jika tidak ada)
2. `~/.gemini/.env`
3. `~/.env`

**Note**: Variables dimuat dari file pertama yang ditemukan, tidak merged.

---

## Konfigurasi

### Struktur Konfigurasi

Gemini CLI mendukung konfigurasi multi-level dengan prioritas:

1. **System level** (lowest priority)
2. **User level**
3. **Workspace level** (highest priority)

### Lokasi File Konfigurasi

#### Linux/macOS

| Level | Path |
|-------|------|
| System | `/etc/gemini-cli/settings.json` |
| User | `~/.gemini/settings.json` |
| Workspace | `./.gemini/settings.json` |

#### Windows

| Level | Path |
|-------|------|
| System | `%ProgramData%\gemini-cli\settings.json` |
| User | `%USERPROFILE%\.gemini\settings.json` |
| Workspace | `.\.\gemini\settings.json` |

### Metode Konfigurasi

1. **Environment variables** (e.g., `GEMINI_API_KEY`)
2. **Command-line arguments** (e.g., `--model gemini-2.5-pro`)
3. **Settings files** (`settings.json`)

### Edit Settings via CLI

```bash
# Buka settings editor
/settings

# Editor akan membuka dengan validasi otomatis
# Beberapa perubahan applied langsung
# Sebagian lainnya butuh restart CLI
```

### Contoh settings.json

```json
{
  "model": "gemini-2.5-pro",
  "temperature": 0.7,
  "maxOutputTokens": 8192,
  "mcpServers": {
    "my-server": {
      "command": "node",
      "args": ["path/to/server.js"]
    }
  },
  "tools": {
    "shell": {
      "enabled": true,
      "enableInteractiveShell": true
    },
    "web": {
      "enabled": true
    }
  },
  "context": {
    "fileFiltering": "git-aware"
  },
  "advanced": {
    "bugCommand": "custom-bug-reporter"
  }
}
```

---

## Penggunaan Dasar

### Menjalankan Gemini CLI

```bash
# Cara standard
gemini

# Dengan options
gemini --model gemini-2.5-flash
gemini --sandbox
gemini --include-directories /path/to/dir1,/path/to/dir2
```

### REPL Interaktif

Gemini CLI berjalan sebagai REPL (Read-Eval-Print Loop):

```
> Your prompt here...
(Model responds with tools execution if needed)
(Final answer displayed)

> Next prompt...
```

### Natural Language Prompts

```bash
# Contoh prompts
> Explain the code in main.py
> Refactor this function to use async/await
> Find all TODO comments in src/
> Create a new feature for user authentication
> Debug this error: [paste error message]
```

### Slash Commands

Prefix dengan `/` untuk meta-control:

```bash
/help          # Show help
/model         # Select model
/settings      # Edit settings
/docs          # Open documentation
/about         # Show version info
/exit          # Quit CLI
```

### At Commands (@)

Include file/directory content:

```bash
# Single file
@path/to/file.txt Explain this file

# Directory
@src/components/ Summarize these components

# With spaces (escape dengan backslash)
@My\ Documents/report.md Review this report
```

**Git-aware filtering**: Otomatis exclude `.git/`, `node_modules/`, `.env`, dll.

### Shell Mode (!)

Execute shell commands:

```bash
# Single command
!ls -la
!git status
!npm install

# Toggle shell mode
!
# (sekarang semua input dijalankan sebagai shell command)
# (ketik '!' lagi untuk exit shell mode)
```

**Environment variable**: Saat command dijalankan, `GEMINI_CLI=1` di-set di subprocess.

### Non-interactive Mode / Headless

```bash
# Pipe input
echo "Explain React hooks" | gemini

# Dengan --prompt flag
gemini --prompt "Generate a README for this project"
gemini -p "Refactor main.js"

# Scripting
result=$(gemini -p "Summarize error.log")
echo "$result" > summary.txt
```

---

## Perintah CLI

### Slash Commands Lengkap

#### Informasi & Help

| Command | Deskripsi |
|---------|-----------|
| `/about` | Show version info (untuk filing issues) |
| `/help` | Display help information |
| `/docs` | Buka dokumentasi di browser |
| `/shortcuts` | Toggle shortcuts panel (atau tekan `?` saat prompt kosong) |

#### Autentikasi & Model

| Command | Deskripsi |
|---------|-----------|
| `/auth` | Buka dialog untuk ganti autentikasi method |
| `/model` | Buka dialog untuk pilih Gemini model |
| `/privacy` | Display Privacy Notice |

#### Settings & Konfigurasi

| Command | Deskripsi |
|---------|-----------|
| `/settings` | Buka settings editor |
| `/theme` | Ganti visual theme |
| `/vim` | Toggle vim mode on/off |
| `/editor` | Pilih editor yang didukung |

#### Session Management

| Command | Deskripsi |
|---------|-----------|
| `/chat save <tag>` | Save conversation dengan tag |
| `/chat resume <tag>` | Resume conversation dari tag |
| `/chat list` | List semua saved chats (project-scoped) |
| `/chat delete <tag>` | Delete saved chat checkpoint |
| `/chat share [file]` | Write conversation ke Markdown/JSON |
| `/resume` | Browse dan resume previous sessions (interactive) |
| `/clear` | Clear terminal screen (Ctrl+L) |
| `/compress` | Replace chat context dengan summary (save tokens) |

#### File & Directory Management

| Command | Deskripsi |
|---------|-----------|
| `/dir add <path>` | Add directory ke workspace |
| `/dir show` | Display semua directories di workspace |
| `/init` | Generate `GEMINI.md` context file |

#### Memory & Context

| Command | Deskripsi |
|---------|-----------|
| `/memory add <text>` | Tambah text ke AI memory |
| `/memory list` | List paths dari GEMINI.md files |
| `/memory show` | Display full hierarchical memory |
| `/memory refresh` | Reload memory dari GEMINI.md files |

#### Tools & Extensions

| Command | Deskripsi |
|---------|-----------|
| `/tools` | List available tools |
| `/tools desc` | Show tools dengan descriptions |
| `/extensions` | List active extensions |
| `/skills list` | List semua discovered Agent Skills |
| `/skills enable <name>` | Enable specific skill |
| `/skills disable <name>` | Disable specific skill |
| `/skills reload` | Refresh skill list |

#### MCP Servers

| Command | Deskripsi |
|---------|-----------|
| `/mcp` atau `/mcp list` | List configured MCP servers dan tools |
| `/mcp desc` | List dengan descriptions |
| `/mcp schema` | List dengan descriptions dan schemas |
| `/mcp refresh` | Restart semua MCP servers |
| `/mcp auth [server]` | Authenticate dengan OAuth-enabled MCP server |

#### IDE & Integration

| Command | Deskripsi |
|---------|-----------|
| `/ide enable` | Enable IDE integration |
| `/ide disable` | Disable IDE integration |
| `/ide install` | Install IDE companion |
| `/ide status` | Check IDE integration status |

#### Debugging & Development

| Command | Deskripsi |
|---------|-----------|
| `/introspect` | Debug info (session state, sub-agents, hooks) |
| `/stats` | Display session statistics (token usage, duration) |
| `/bug [headline]` | File issue di GitHub (customizable via settings) |

#### Checkpointing & Restore

| Command | Deskripsi |
|---------|-----------|
| `/restore [tool_call_id]` | Restore files ke state sebelum tool execution |
| `/rewind` | Navigate backward dalam conversation history |

#### Hooks Management

| Command | Deskripsi |
|---------|-----------|
| `/hooks list` | Display registered hooks dengan status |
| `/hooks enable <name>` | Enable hook by name |
| `/hooks disable <name>` | Disable hook by name |
| `/hooks enable-all` | Enable semua hooks |
| `/hooks disable-all` | Disable semua hooks |

#### Policies

| Command | Deskripsi |
|---------|-----------|
| `/policies list` | List active policies grouped by mode |

#### Utilities

| Command | Deskripsi |
|---------|-----------|
| `/copy` | Copy last output ke clipboard |
| `/bashes` atau `/shells` | Toggle background shells view |
| `/setup-github` | Setup GitHub Actions untuk triage issues/PRs |
| `/terminal-setup` | Configure terminal keybindings untuk multiline input |

#### Exit

| Command | Deskripsi |
|---------|-----------|
| `/exit` atau `/quit` | Exit Gemini CLI |

### Keyboard Shortcuts

#### Input Prompt Shortcuts

| Shortcut | Action |
|----------|--------|
| `Alt+Z` atau `Cmd+Z` | Undo |
| `Shift+Alt+Z` atau `Shift+Cmd+Z` | Redo |
| `Ctrl+L` | Clear screen |
| `?` (saat prompt kosong) | Toggle shortcuts panel |
| `Tab` (double) | Switch between minimal/full UI |

#### Vim Mode (jika enabled)

**NORMAL Mode:**
- `h`, `j`, `k`, `l`: Navigate
- `w`, `b`, `e`: Jump by words
- `0`, `$`, `^`: Line start/end
- `G`: Go to line, `gg`: First line
- `x`: Delete character
- `dd`: Delete line
- `dw`: Delete word
- `c`, `cc`, `cw`: Change commands
- `i`, `a`, `o`, `O`: Insert mode
- `.`: Repeat last command
- Count support: `3h`, `5w`, `10G`

**INSERT Mode:**
- Standard text input
- `Esc`: Return to NORMAL mode

---

## Model Selection

### Perintah /model

```bash
/model
```

Membuka dialog dengan opsi:

| Option | Description | Models |
|--------|-------------|---------|
| **Auto (Gemini 3)** | System otomatis pilih Gemini 3 terbaik | gemini-3-pro-preview, gemini-3-flash-preview |
| **Auto (Gemini 2.5)** | System otomatis pilih Gemini 2.5 terbaik | gemini-2.5-pro, gemini-2.5-flash |
| **Manual** | Pilih model spesifik | Any available model |

### Best Practices

1. **Default ke Auto**: Untuk kebanyakan user, Auto mode balance speed dan performance
2. **Switch ke Pro**: Jika butuh reasoning dan creativity lebih tinggi
3. **Switch ke Flash/Flash-Lite**: Jika butuh respons cepat

### Use Cases

| Task Type | Recommended Model |
|-----------|-------------------|
| Debugging kompleks multi-stage | Pro |
| Building architecture/scaffolding | Pro (via Auto) |
| Generating CSS | Flash (via Auto) |
| Converting JSON ke YAML | Flash atau Flash-Lite |
| Mixed complexity tasks | Auto (Gemini 2.5) |

### Gemini 3 Access

**Note**: Gemini 3 tidak available di semua account types.

**Enable Gemini 3:**

```bash
# Via /settings
/settings

# Enable "Preview Features"
# Gemini 3 Pro dan Gemini 3 Flash akan muncul di opsi Auto
```

### Flag --model

```bash
# Specify model saat startup
gemini --model gemini-2.5-pro
gemini --model gemini-2.5-flash
gemini --model gemini-3-flash-preview
```

**Note**: Flag `--model` tidak override model yang digunakan sub-agents.

---

## Tools dan API

### Built-in Tools

Gemini CLI menyediakan tools bawaan yang digunakan model untuk berinteraksi dengan environment lokal.

#### 1. File System Tools

##### list_directory (ReadFolder)

**Tool name**: `list_directory`  
**File**: `ls.ts`

**Parameters**:
- `path` (string, required): Absolute path ke directory
- `ignore` (array of strings, optional): Glob patterns untuk exclude (e.g., `["*.log", ".git"]`)

**Behavior**: List nama files dan subdirectories dalam directory.

##### read_file (ReadFile)

**Tool name**: `read_file`  
**File**: `read-file.ts`

**Parameters**:
- `path` (string, required): Absolute path ke file
- `offset` (number, optional): Line number untuk start reading (0-based, butuh `limit`)
- `limit` (number, optional): Max lines untuk read (default: 2000)

**Behavior**:
- **Text files**: Returns content, dengan truncation info jika ada
- **Image/Audio/PDF**: Returns base64-encoded data untuk model consumption
- **Binary files**: Skip dengan message

**Supported media**: Images (PNG, JPEG, GIF, WebP), Audio (MP3, WAV, OGG, FLAC), PDF

##### write_file (WriteFile)

**Tool name**: `write_file`  
**File**: `write-file.ts`

**Parameters**:
- `file_path` (string, required): Absolute path ke file
- `content` (string, required): Content untuk ditulis

**Behavior**:
- Write content ke file
- Create parent directories jika tidak ada
- **Confirmation required**: Shows diff dan ask user approval

**Output**: Success message (e.g., `Successfully overwrote file: /path/to/file.txt`)

##### grep (Search)

**Tool name**: `grep`  
**File**: `grep.ts`

**Parameters**:
- `pattern` (string, required): Regex pattern untuk search
- `path` (string, optional): Directory path untuk search (default: cwd)
- `include` (string, optional): Glob pattern untuk filter files (e.g., `"*.js"`, `"src/**/*.{ts,tsx}"`)

**Behavior**:
- Use `git grep` jika available (fast)
- Fallback ke system `grep` atau JavaScript search
- Git-aware filtering (respect `.gitignore`)

**Output**: List matches dengan file path dan line number

##### glob (FindFiles)

**Tool name**: `glob`  
**File**: `glob.ts`

**Parameters**:
- `pattern` (string, required): Glob pattern untuk find files

**Behavior**: Find files matching glob pattern

##### edit (EditFile)

**Tool name**: `edit`  
**File**: `edit.ts`

**Parameters**: (Tool-specific, untuk in-place modifications)

**Behavior**:
- Perform in-place file modifications
- **Confirmation required** untuk sensitive operations

##### read_many_files (ReadManyFiles)

**Tool name**: `read_many_files`  
**File**: `read-many-files.ts`

**Parameters**:
- Multiple file paths atau glob patterns

**Behavior**:
- Read dan concatenate content dari multiple files
- Digunakan oleh `@` command
- Git-aware filtering

**Output**: Combined content dengan file indicators

#### 2. Shell Tool

##### run_shell_command

**Tool name**: `run_shell_command`  
**File**: `shell.ts`

**Parameters**:
- `command` (string, required): Shell command untuk execute
- `description` (string, optional): Brief description (shown ke user)
- `directory` (string, optional): Directory untuk execute command (relative ke project root)

**Behavior**:
- Execute command sebagai subprocess
- **Windows**: `powershell.exe -NoProfile -Command` (atau custom `ComSpec`)
- **Linux/macOS**: `bash -c`
- Support background processes dengan `&`
- Support interactive commands (`vim`, `git rebase -i`) jika `tools.shell.enableInteractiveShell=true`

**Returns**:
- Command executed
- Directory
- Stdout
- Stderr
- Error messages
- Exit code
- Signal (jika terminated by signal)
- Background PIDs

**Environment**: `GEMINI_CLI=1` di-set di subprocess

**Interactive mode**:
- Integrated pseudo-terminal (pty)
- Press `Tab` untuk focus ke interactive shell
- TUI rendered correctly

**Examples**:

```javascript
// List files
run_shell_command(command="ls -la")

// Run script di directory spesifik
run_shell_command(
  command="./my_script.sh",
  directory="scripts",
  description="Run my custom script"
)

// Start background server
run_shell_command(
  command="npm run dev &",
  description="Start development server in background"
)
```

#### 3. Web Fetch Tool

**Tool name**: `web_fetch`  
**Behavior**: Retrieve content dari URLs untuk real-time information

### Tools API

**Location**: `packages/core/src/tools/`

**Architecture**:
- Tools didefinisikan sebagai classes dengan schema
- Registered di global tool registry
- Called by model via Gemini API
- Results returned ke model untuk further processing

**Discovery & Execution Flow**:

1. CLI presents tool definitions (schemas) ke Gemini model
2. Model decides kapan call tools berdasarkan user prompt
3. Core executes tool dan returns results
4. Model processes results ke user-facing response

### Custom Tools via MCP

Extend tools dengan MCP servers (lihat section MCP Servers).

---

## Extensions

### Apa itu Extensions?

Extensions adalah packages yang bundle:
- Prompts
- MCP servers
- Custom commands
- Hooks
- Sub-agents
- Agent Skills

Extensions dirancang easily installable dan shareable.

### Managing Extensions

#### List Extensions

```bash
# Interactive
gemini extensions

# Non-interactive
gemini extensions list
```

#### Install Extension

```bash
# Dari GitHub repository
gemini extensions install https://github.com/GoogleCloudPlatform/cloud-run-mcp

# Dari local path
gemini extensions install /path/to/extension

# Proses instalasi:
# 1. CLI fetch extension
# 2. Show confirmation dialog (security)
# 3. User approve
# 4. Extension installed dan available
```

#### Update Extensions

```bash
gemini extensions update
gemini extensions update <extension-name>
```

#### Enable/Disable Extensions

```bash
gemini extensions enable <extension-name>
gemini extensions disable <extension-name>
```

#### Uninstall Extension

```bash
gemini extensions uninstall <extension-name>
```

### Extension Gallery

Browse extensions di: [Gemini CLI Extensions Gallery](https://geminicli.com/extensions)

### Writing Extensions

**Resources**:
- [Writing Extensions Guide](https://geminicli.com/docs/extensions/writing/)
- [Extensions Reference](https://geminicli.com/docs/extensions/reference/)
- [Best Practices](https://geminicli.com/docs/extensions/best-practices/)
- [Releasing Extensions](https://geminicli.com/docs/extensions/releasing/)

---

## MCP Servers

### Apa itu MCP (Model Context Protocol)?

MCP adalah open-source protocol yang standardize komunikasi antara LLM dengan external tools dan services.

**MCP Server enables Gemini CLI untuk**:
- **Discover tools**: List tools, descriptions, parameters via schema definitions
- **Execute tools**: Call tools dengan arguments dan receive responses
- **Access resources**: Read data dari resources (files, API payloads, reports, dll)

### Core Integration Architecture

**Location**: `packages/core/src/tools/`

**Flow**:

1. **Server iteration**: Iterate configured servers di `mcpServers`
2. **Connection**: Establish connection via transport (Stdio, SSE, HTTP)
3. **Tool discovery**: Fetch tool definitions via MCP protocol
4. **Schema sanitization**: Validate dan sanitize schemas untuk Gemini API compatibility
5. **Registration**: Register tools di global registry dengan conflict resolution
6. **Resource registration**: Register exposed resources

### Konfigurasi MCP Servers

#### Lokasi Konfigurasi

Edit `settings.json`:

```bash
/settings
```

#### Global MCP Settings

```json
{
  "mcp": {
    "serverCommand": "node /path/to/default-server.js",
    "allowed": ["my-trusted-server", "another-server"],
    "excluded": ["experimental-server"]
  }
}
```

**Properties**:
- `mcp.serverCommand` (string): Global command untuk start MCP server
- `mcp.allowed` (array): Whitelist server names (hanya yang di list akan diconnect)
- `mcp.excluded` (array): Blacklist server names

#### Server-Specific Configuration

```json
{
  "mcpServers": {
    "my-server": {
      "command": "node",
      "args": ["path/to/server.js"],
      "env": {
        "API_KEY": "your-key"
      }
    },
    "remote-server": {
      "url": "https://example.com/mcp",
      "headers": {
        "Authorization": "Bearer token"
      }
    },
    "http-server": {
      "httpUrl": "https://example.com/mcp-http"
    }
  }
}
```

**Transport Types**:

| Property | Transport Type | Use Case |
|----------|----------------|----------|
| `command` + `args` | Stdio | Local MCP servers (subprocess) |
| `url` | SSE (Server-Sent Events) | Remote streaming MCP servers |
| `httpUrl` | Streamable HTTP | Remote HTTP MCP servers |

**Additional Properties**:
- `env`: Environment variables untuk server
- `headers`: HTTP headers untuk SSE/HTTP transports
- `timeout`: Connection timeout (milliseconds)
- `trust`: Bypass confirmation prompts (boolean)
- `description`: Server description
- `includeTools`: Array tool names untuk include
- `excludeTools`: Array tool names untuk exclude

### OAuth Support (Remote MCP)

#### Automatic OAuth Discovery

```json
{
  "mcpServers": {
    "oauth-server": {
      "url": "https://example.com/mcp"
    }
  }
}
```

CLI akan otomatis:
- Detect saat server require OAuth (401 responses)
- Discover OAuth endpoints dari server metadata
- Perform dynamic client registration
- Handle OAuth flow dan token management

#### Manual OAuth Configuration

```json
{
  "mcpServers": {
    "oauth-server": {
      "url": "https://example.com/mcp",
      "oauth": {
        "authorizationUrl": "https://auth.example.com/authorize",
        "tokenUrl": "https://auth.example.com/token",
        "clientId": "your-client-id",
        "clientSecret": "your-client-secret",
        "scopes": ["read", "write"]
      }
    }
  }
}
```

#### OAuth Authentication via CLI

```bash
# List OAuth-enabled servers
/mcp auth

# Authenticate dengan server spesifik
/mcp auth my-oauth-server
```

### MCP Commands

```bash
# List servers dan tools
/mcp
/mcp list
/mcp ls

# Show dengan descriptions
/mcp desc

# Show dengan schemas
/mcp schema

# Refresh (restart servers)
/mcp refresh

# OAuth authentication
/mcp auth [server-name]
```

### Connection States

**MCPServerStatus**:
- `DISCONNECTED`: Not connected atau has errors
- `CONNECTING`: Connection attempt in progress
- `CONNECTED`: Connected dan ready

### Schema Processing

Untuk Gemini API compatibility:
- Strip `$schema` properties
- Remove `additionalProperties`
- Remove default values dari `anyOf` (Vertex AI compatibility)
- Sanitize tool names
- Resolve conflicts dengan auto-prefixing

### Command-line MCP Management

```bash
# Add MCP server via CLI
gemini mcp add <server-name> --command "node server.js"
gemini mcp add <server-name> --url "https://example.com/mcp"

# Options:
# -e, --env KEY=value: Set environment variables
# -H, --header "X-Api-Key: abc": Set HTTP headers
# --timeout 5000: Connection timeout (ms)
# --trust: Bypass confirmation prompts
# --description "My server": Server description
# --include-tools tool1,tool2: Include specific tools
# --exclude-tools tool3,tool4: Exclude specific tools
```

### Example: Cloud Run MCP Extension

```bash
# Install extension
gemini extensions install https://github.com/GoogleCloudPlatform/cloud-run-mcp

# Verify
gemini extensions list

# Extension akan add MCP server untuk Cloud Run operations
# Tools available via /mcp list
```

---

## Fitur Advanced

### 1. Headless Mode

**Use case**: Scripting, automation, CI/CD pipelines

```bash
# Pipe input
echo "Summarize error.log" | gemini

# Dengan --prompt flag
gemini --prompt "Generate README"
gemini -p "Refactor code"

# Output ke file
gemini -p "Explain main.py" > explanation.txt

# Dalam script
#!/bin/bash
result=$(gemini -p "Analyze test results")
if [[ $result == *"FAILED"* ]]; then
  echo "Tests failed"
  exit 1
fi
```

**Authentication**: Use existing cached credentials atau set via environment variables.

### 2. Checkpointing

**Purpose**: Save dan restore workspace state

**Automatic Checkpoints**:
- Created sebelum file modifications
- Allows undo via `/restore`

**Manual Checkpoints** (Chat state):

```bash
# Save conversation
/chat save my-checkpoint

# List checkpoints
/chat list

# Resume checkpoint
/chat resume my-checkpoint

# Delete checkpoint
/chat delete my-checkpoint

# Share conversation
/chat share conversation.md
/chat share conversation.json
```

**Checkpoint Location**:
- Linux/macOS: `~/.gemini/tmp/<project_hash>/`
- Windows: `C:\Users\<User>\.gemini\tmp\<project_hash>\`

**Project-scoped**: Checkpoints hanya accessible dari project yang sama.

### 3. Sandboxing

**Purpose**: Isolate tool execution dalam secure container

```bash
# Run dalam sandbox
gemini --sandbox

# Atau via Docker
docker run -it gcr.io/gemini-cli/sandbox
```

**Benefits**:
- Security isolation
- Prevent system-wide side effects
- Test untrusted code safely

### 4. Trusted Folders

**Purpose**: Security feature untuk control project access

**Configuration**:

```json
{
  "trustedFolders": [
    "/home/user/safe-projects",
    "/workspace/verified-repos"
  ]
}
```

**Behavior**:
- Projects di trusted folders: Full capabilities
- Untrusted projects: Restricted shell/file access dengan confirmations

### 5. .geminiignore

**Purpose**: Exclude files/directories dari tool access

**Location**: `.geminiignore` di project root

**Format**: Mirip `.gitignore`

```
# .geminiignore example
node_modules/
dist/
build/
.env
*.log
secrets.json
```

**Use cases**:
- Exclude large files
- Protect sensitive data
- Skip irrelevant build artifacts

### 6. Context Files (GEMINI.md)

**Purpose**: Persistent hierarchical context untuk projects

**Generate**:

```bash
/init
```

CLI akan analyze current directory dan generate tailored `GEMINI.md`.

**Location hierarchy**:
- Global: `~/.gemini/GEMINI.md`
- Project root: `./GEMINI.md`
- Subdirectories: `./subdir/GEMINI.md`

**Behavior**: CLI load dan merge GEMINI.md files hierarchically.

**Management**:

```bash
# Show current memory
/memory show

# List GEMINI.md paths
/memory list

# Refresh memory
/memory refresh

# Add to memory
/memory add "Use TypeScript for all new files"
```

**Example GEMINI.md**:

```markdown
# Project Context

## Tech Stack
- Language: TypeScript
- Framework: React
- Build: Vite

## Coding Standards
- Use functional components
- Prefer hooks over class components
- Add JSDoc comments for public APIs

## Project Structure
- /src/components - React components
- /src/utils - Utility functions
- /src/hooks - Custom hooks
```

### 7. System Prompt Override

**Purpose**: Customize core instructions given ke model

**Environment variable**: `GEMINI_SYSTEM_MD`

```bash
export GEMINI_SYSTEM_MD="You are a senior Go developer specializing in microservices..."
```

**Use case**: Enterprise/organization-wide guidelines

### 8. Token Caching

**Purpose**: Reduce API costs dengan cache context

**How it works**:
- Cache portions of static context
- Subsequent calls reuse cached tokens
- Reduce token count (cost savings)

**Configuration**:

```json
{
  "tokenCaching": {
    "enabled": true,
    "maxCachedTokens": 100000
  }
}
```

**Best for**: Large codebases, long sessions, repetitive context

**Note**: Cached token info displayed dengan API key auth, tidak dengan OAuth (currently).

### 9. Agent Skills

**Purpose**: On-demand expertise dan specialized workflows

```bash
# List skills
/skills list

# Enable skill
/skills enable <skill-name>

# Disable skill
/skills disable <skill-name>

# Reload skills
/skills reload
```

**Skill tiers**:
- Workspace skills
- User skills
- Extension skills

### 10. Sub-agents (Preview)

**Purpose**: Delegate tasks ke specialized agents

**Status**: Preview feature

**Use case**: Complex multi-step workflows dengan specialized expertise

### 11. Hooks

**Purpose**: Intercept dan customize CLI behavior di lifecycle events

```bash
# List hooks
/hooks list

# Enable hook
/hooks enable <hook-name>

# Disable hook
/hooks disable <hook-name>

# Enable all
/hooks enable-all

# Disable all
/hooks disable-all
```

**Use cases**:
- Pre/post command execution
- Custom logging
- Integration dengan external systems

### 12. Custom Commands

**Purpose**: Create shortcuts untuk frequently used prompts

**Documentation**: [Custom Commands Guide](https://geminicli.com/docs/cli/custom-commands/)

**Example**:

```json
{
  "customCommands": {
    "/review": {
      "prompt": "Review this code for bugs, performance issues, and best practices"
    },
    "/commit": {
      "prompt": "Generate a conventional commit message for staged changes"
    }
  }
}
```

Usage:

```bash
/review
/commit
```

### 13. Telemetry

**Purpose**: Observability untuk usage dan performance monitoring

**Configuration**:

```json
{
  "telemetry": {
    "enabled": true,
    "endpoint": "https://telemetry.example.com",
    "includeToolUsage": true
  }
}
```

**Data collected** (configurable):
- Command usage
- Tool calls
- Session duration
- Error rates
- Performance metrics

**Opt-out**: Set `telemetry.enabled: false`

### 14. Plan Mode (Experimental)

**Purpose**: Safe read-only mode untuk planning complex changes

**Status**: Experimental

**Use case**: Plan refactoring/migrations tanpa execute changes

### 15. Enterprise Configuration

**Purpose**: Deploy dan manage CLI di enterprise environments

**Features**:
- Centralized settings management
- Policy enforcement
- Team-wide configurations
- SSO integration (via OAuth)

**Documentation**: [Enterprise Configuration Guide](https://geminicli.com/docs/cli/enterprise/)

---

## Release Channels

Gemini CLI memiliki 3 release channels:

### 1. Stable (Recommended)

**Frequency**: Weekly  
**Tag**: `latest` (default)

```bash
npm install -g @google/gemini-cli
npm install -g @google/gemini-cli@latest
```

**Stability**: Fully vetted, production-ready

### 2. Preview

**Frequency**: Weekly  
**Tag**: `preview`

```bash
npm install -g @google/gemini-cli@preview
```

**Stability**: Not fully vetted, may contain regressions/issues

**Purpose**: Early access ke new features

### 3. Nightly

**Frequency**: Daily  
**Tag**: `nightly`

```bash
npm install -g @google/gemini-cli@nightly
```

**Stability**: All changes dari main branch, pending validations

**Purpose**: Test bleeding-edge changes, help find bugs

---

## Troubleshooting

### Common Issues

#### 1. Connection Errors

```bash
# Check API key
echo $GEMINI_API_KEY

# Verify authentication
/auth

# Re-authenticate
gemini
# Select authentication method
```

#### 2. Tool Execution Failures

```bash
# Check tool status
/tools

# Check MCP servers
/mcp list

# Refresh MCP connections
/mcp refresh
```

#### 3. Permission Errors

```bash
# Check trusted folders
cat ~/.gemini/settings.json | grep trustedFolders

# Add current directory ke trusted folders
# Edit settings.json atau via /settings
```

#### 4. Performance Issues

```bash
# Check session stats
/stats

# Compress context untuk save tokens
/compress

# Clear dan restart
/clear
/exit
gemini
```

#### 5. Extension Issues

```bash
# List extensions
gemini extensions list

# Reinstall problematic extension
gemini extensions uninstall <name>
gemini extensions install <url>
```

### Debug Tools

```bash
# Session debugging info
/introspect

# Version info (untuk filing issues)
/about

# File bug report
/bug Issue headline here
```

### Getting Help

- **Documentation**: https://geminicli.com/docs
- **GitHub Issues**: https://github.com/google-gemini/gemini-cli/issues
- **FAQ**: https://geminicli.com/docs/faq
- **Troubleshooting Guide**: https://geminicli.com/docs/troubleshooting

---

## Resources & Links

### Official Documentation

- **Main Docs**: https://geminicli.com/docs
- **Get Started**: https://geminicli.com/docs/get-started
- **CLI Reference**: https://geminicli.com/docs/cli/commands
- **Tools API**: https://geminicli.com/docs/tools
- **Extensions**: https://geminicli.com/docs/extensions
- **MCP Servers**: https://geminicli.com/docs/mcp

### GitHub

- **Repository**: https://github.com/google-gemini/gemini-cli
- **Issues**: https://github.com/google-gemini/gemini-cli/issues
- **Releases**: https://github.com/google-gemini/gemini-cli/releases

### Google Resources

- **Google AI Studio** (API keys): https://aistudio.google.com/app/apikey
- **Gemini for Google Cloud**: https://cloud.google.com/gemini
- **Vertex AI**: https://cloud.google.com/vertex-ai

### Community

- **Extension Gallery**: https://geminicli.com/extensions
- **Codelabs**: https://codelabs.developers.google.com/gemini-cli-hands-on

---

**Dokumentasi ini dibuat berdasarkan sumber resmi dari geminicli.com dan dokumentasi terkait per 17 Februari 2026.**

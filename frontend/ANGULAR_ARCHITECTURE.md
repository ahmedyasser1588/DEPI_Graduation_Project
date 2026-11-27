# Angular Frontend Architecture & Guidelines
> **AgentSquad Enterprise — Frontend Specification**

## Overview
The frontend is built using **Angular (v17/v18+ with Standalone Components & Signals)**, communicating with the FastAPI backend on `http://localhost:8001/api/v1`.

## Recommended Angular Structure

```text
frontend/src/app/
├── core/                        # Singleton services & cross-cutting concerns
│   ├── guards/                  # AuthGuard, WorkspaceGuard
│   ├── interceptors/            # JwtInterceptor, ErrorInterceptor
│   └── services/                # AuthService, ApiService, ThemeService
│
├── shared/                      # Reusable UI components & pipes
│   ├── components/              # DeliverableCardComponent, AgentAvatarComponent, Navbar, Sidebar
│   └── pipes/                   # MarkdownPipe, TimeAgoPipe
│
├── features/                    # Feature modules / standalone pages
│   ├── auth/                    # Login, Register, ForgotPassword
│   ├── workspace/               # Workspace switcher, settings, team members
│   ├── marketplace/             # Agent Catalog, Hiring dialogs ($5/mo per employee)
│   ├── employees/               # Active provisioned workforce directory
│   ├── chat/                    # 1-on-1 direct agent chat, deliverable preview & approval
│   ├── deliverables/            # Versioned deliverables list, status tracker, Notion sync
│   └── integrations/            # Notion, Google Drive, WhatsApp status & connect buttons
│
├── models/                      # TypeScript interfaces matching backend Pydantic schemas
│   ├── user.model.ts
│   ├── workspace.model.ts
│   ├── agent.model.ts
│   └── deliverable.model.ts
│
└── environments/
    ├── environment.ts           # dev: apiUrl = 'http://localhost:8001/api/v1'
    └── environment.prod.ts      # prod settings
```

## Real-Time AI Agent Communication
- Use **SSE (Server-Sent Events)** or **WebSockets** for streaming token-by-token responses from the LangGraph supervisor/agents to the Chat interface.
- Render deliverables in rich interactive Markdown cards with action buttons ("Request Revision", "Approve", "Sync to Notion").

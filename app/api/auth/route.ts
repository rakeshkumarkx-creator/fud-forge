import { NextRequest, NextResponse } from "next/server"
import { readFile, writeFile, mkdir } from "fs/promises"
import { existsSync } from "fs"
import path from "path"
import crypto from "crypto"

export const runtime = "nodejs"
export const dynamic = "force-dynamic"

const TMP = "/data/user/0/ai.antigem/files/usr/tmp"
const USERS_FILE = path.join(TMP, "fudkaro_users.json")
const COOKIE_NAME = "fudkaro_session"
const SECRET = process.env.FUDKARO_AUTH_SECRET || "fudkaro-local-secret-key-2026"

interface UserRecord {
  username: string
  salt: string
  hash: string
  createdAt: string
}

async function loadUsers(): Promise<Record<string, UserRecord>> {
  if (!existsSync(USERS_FILE)) return {}
  try {
    return JSON.parse(await readFile(USERS_FILE, "utf-8"))
  } catch {
    return {}
  }
}

async function saveUsers(users: Record<string, UserRecord>) {
  if (!existsSync(TMP)) await mkdir(TMP, { recursive: true })
  await writeFile(USERS_FILE, JSON.stringify(users, null, 2), "utf-8")
}

function hashPassword(password: string, salt: string): string {
  return crypto.scryptSync(password, salt, 64).toString("hex")
}

function signToken(username: string): string {
  const payload = Buffer.from(JSON.stringify({ u: username, t: Date.now() })).toString("base64url")
  const sig = crypto.createHmac("sha256", SECRET).update(payload).digest("base64url")
  return `${payload}.${sig}`
}

function verifyToken(token: string | undefined): string | null {
  if (!token || !token.includes(".")) return null
  const [payload, sig] = token.split(".")
  const expected = crypto.createHmac("sha256", SECRET).update(payload).digest("base64url")
  if (sig.length !== expected.length || !crypto.timingSafeEqual(Buffer.from(sig), Buffer.from(expected))) {
    return null
  }
  try {
    const data = JSON.parse(Buffer.from(payload, "base64url").toString("utf-8"))
    return typeof data.u === "string" ? data.u : null
  } catch {
    return null
  }
}

export async function GET(req: NextRequest) {
  const token = req.cookies.get(COOKIE_NAME)?.value
  const user = verifyToken(token)
  return NextResponse.json({ authenticated: Boolean(user), user })
}

export async function POST(req: NextRequest) {
  try {
    const body = await req.json()
    const action = String(body.action || "")

    if (action === "logout") {
      const res = NextResponse.json({ ok: true })
      res.cookies.delete(COOKIE_NAME)
      return res
    }

    const rawUser = String(body.username || "").trim().toLowerCase()
    const password = String(body.password || "")

    if (!rawUser || rawUser.length < 3 || !/^[a-z0-9_.-]+$/.test(rawUser)) {
      return NextResponse.json({ error: "Username kam se kam 3 chars (a-z, 0-9, _, .) hona chahiye" }, { status: 400 })
    }
    if (!password || password.length < 4) {
      return NextResponse.json({ error: "Password kam se kam 4 chars hona chahiye" }, { status: 400 })
    }

    const users = await loadUsers()

    if (action === "signup") {
      if (users[rawUser]) {
        return NextResponse.json({ error: "Ye username pehle se bana hai, Login karein" }, { status: 409 })
      }
      const salt = crypto.randomBytes(16).toString("hex")
      users[rawUser] = {
        username: rawUser,
        salt,
        hash: hashPassword(password, salt),
        createdAt: new Date().toISOString(),
      }
      await saveUsers(users)
    } else if (action === "login") {
      const rec = users[rawUser]
      if (!rec) {
        return NextResponse.json({ error: "User nahi mila — pehle Sign Up karein" }, { status: 401 })
      }
      const computed = hashPassword(password, rec.salt)
      if (computed.length !== rec.hash.length || !crypto.timingSafeEqual(Buffer.from(computed), Buffer.from(rec.hash))) {
        return NextResponse.json({ error: "Galat password" }, { status: 401 })
      }
    } else {
      return NextResponse.json({ error: "Invalid action" }, { status: 400 })
    }

    const res = NextResponse.json({ ok: true, user: rawUser })
    res.cookies.set(COOKIE_NAME, signToken(rawUser), {
      httpOnly: true,
      sameSite: "lax",
      path: "/",
      maxAge: 60 * 60 * 24 * 7,
    })
    return res
  } catch (e: any) {
    return NextResponse.json({ error: e.message || "Auth error" }, { status: 500 })
  }
}

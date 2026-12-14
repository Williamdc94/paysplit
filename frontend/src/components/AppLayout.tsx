import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, NavLink, Navigate, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../lib/auth";
import { cx, LoadingState, Logo } from "./ui";

const NAV = [
  { to: "/dashboard", label: "Dashboard" },
  { to: "/transactions", label: "Transactions" },
  { to: "/destinations", label: "Destination" },
  { to: "/rules", label: "Split Rules" },
];

/** Signed-in pages only. Remembers where you were going so sign-in can send you back. */
export function RequireAuth({ children }: { children: ReactNode }) {
  const { status } = useAuth();
  const location = useLocation();
  if (status === "loading") return <LoadingState label="Opening PaySplit…" />;
  if (status === "anonymous")
    return <Navigate to="/?auth=signin" replace state={{ from: location.pathname + location.search }} />;
  return <>{children}</>;
}

export function AppLayout({ notifications }: { notifications?: ReactNode }) {
  return (
    <div className="min-h-screen bg-page">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-md focus:bg-white focus:px-3 focus:py-2">
        Skip to content
      </a>
      <header className="sticky top-0 z-30 border-b print:hidden border-line bg-white/95 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-[1440px] items-center justify-between gap-4 px-4 sm:px-8">
          <Link to="/dashboard" aria-label="PaySplit dashboard">
            <Logo />
          </Link>
          <nav aria-label="Main" className="hidden h-full md:flex">
            <NavLinks />
          </nav>
          <div className="flex items-center gap-2">
            {notifications}
            <UserMenu />
          </div>
        </div>
        <nav aria-label="Main (mobile)" className="flex h-11 overflow-x-auto border-t border-line px-2 md:hidden">
          <NavLinks />
        </nav>
      </header>
      <main id="main" className="mx-auto max-w-[1440px] px-4 pt-6 pb-16 sm:px-8">
        <Outlet />
      </main>
    </div>
  );
}

function NavLinks() {
  return (
    <>
      {NAV.map((item) => (
        <NavLink
          key={item.to}
          to={item.to}
          className={({ isActive }) =>
            cx(
              "relative flex items-center px-3.5 text-sm whitespace-nowrap transition-colors",
              isActive
                ? "font-semibold text-ink after:absolute after:inset-x-2 after:bottom-0 after:h-[3px] after:rounded-full after:bg-primary"
                : "text-muted hover:text-ink",
            )
          }
        >
          {item.label}
        </NavLink>
      ))}
    </>
  );
}

function UserMenu() {
  const { user, signOut } = useAuth();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onClick = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false);
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", onClick);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onClick);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const initials = `${user?.first_name?.[0] ?? ""}${user?.last_name?.[0] ?? ""}`.toUpperCase() || "?";
  const go = (to: string) => {
    setOpen(false);
    navigate(to);
  };

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-haspopup="menu"
        aria-expanded={open}
        className="flex h-10 items-center gap-2 rounded-[10px] border border-line bg-white px-2 pr-3 text-sm hover:bg-page"
      >
        <span className="grid h-7 w-7 place-items-center rounded-full bg-primary-50 text-xs font-semibold text-primary-600" aria-hidden="true">
          {initials}
        </span>
        <span className="hidden max-w-[120px] truncate sm:inline">{user?.first_name || "Account"}</span>
      </button>
      {open && (
        <div role="menu" className="absolute right-0 mt-2 w-56 overflow-hidden rounded-[12px] border border-line bg-white py-1 shadow-lg">
          <div className="border-b border-line px-4 py-2.5">
            <p className="truncate text-sm font-medium">
              {user?.first_name} {user?.last_name}
            </p>
            <p className="truncate text-xs text-muted">{user?.email}</p>
          </div>
          <MenuItem onClick={() => go("/settings")}>Profile &amp; settings</MenuItem>
          <MenuItem onClick={() => go("/analytics")}>Analytics</MenuItem>
          <MenuItem
            onClick={async () => {
              setOpen(false);
              await signOut();
              navigate("/", { replace: true });
            }}
          >
            Sign out
          </MenuItem>
        </div>
      )}
    </div>
  );
}

function MenuItem({ onClick, children }: { onClick: () => void; children: ReactNode }) {
  return (
    <button role="menuitem" type="button" onClick={onClick} className="block w-full px-4 py-2.5 text-left text-sm hover:bg-page focus:bg-page">
      {children}
    </button>
  );
}

/** Page title + breadcrumb, as on every Figma screen. */
export function PageHeader({ title, crumb, actions }: { title: string; crumb?: string; actions?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-2xl font-semibold">{title}</h1>
        {crumb && (
          <nav aria-label="Breadcrumb" className="mt-1.5 text-sm">
            <Link to="/dashboard" className="text-primary hover:underline">
              Dashboard
            </Link>
            <span className="mx-2 text-subtle" aria-hidden="true">
              /
            </span>
            <span className="text-muted" aria-current="page">
              {crumb}
            </span>
          </nav>
        )}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </div>
  );
}

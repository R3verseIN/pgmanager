import { Navigate, Route, Routes } from "react-router-dom";

import Shell from "./components/layout/Shell";
import { ToastProvider } from "./components/ui/Toast";
import { AuthProvider, useAuth } from "./lib/auth";
import { DataProvider } from "./lib/data";
import DatabaseDetail from "./pages/DatabaseDetail";
import Databases from "./pages/Databases";
import Login from "./pages/Login";
import Overview from "./pages/Overview";
import PgBouncer from "./pages/PgBouncer";
import Restore from "./pages/Restore";
import RestoreDetail from "./pages/RestoreDetail";
import UsersPage from "./pages/Users";

function AuthedApp() {
  return (
    <DataProvider>
      <Shell>
        <Routes>
          <Route path="/" element={<Overview />} />
          <Route path="/databases" element={<Databases />} />
          <Route path="/databases/:name" element={<DatabaseDetail />} />
          <Route path="/users" element={<UsersPage />} />
          <Route path="/restore" element={<Restore />} />
          <Route path="/restore/:name" element={<RestoreDetail />} />
          <Route path="/pgbouncer" element={<PgBouncer />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Shell>
    </DataProvider>
  );
}

function Gate() {
  const { status } = useAuth();

  if (status === "loading") {
    return <div className="min-h-screen bg-ink" aria-hidden="true" />;
  }
  if (status === "anonymous") {
    return <Login />;
  }
  return <AuthedApp />;
}

export default function App() {
  return (
    <ToastProvider>
      <AuthProvider>
        <Gate />
      </AuthProvider>
    </ToastProvider>
  );
}

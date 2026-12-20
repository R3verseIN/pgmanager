import { Navigate, Route, Routes } from "react-router-dom";

import Shell from "./components/Shell";
import { ToastProvider } from "./components/Toast";
import { DataProvider } from "./lib/data";
import Databases from "./pages/Databases";
import Overview from "./pages/Overview";
import UsersPage from "./pages/Users";

export default function App() {
  return (
    <ToastProvider>
      <DataProvider>
        <Shell>
          <Routes>
            <Route path="/" element={<Overview />} />
            <Route path="/databases" element={<Databases />} />
            <Route path="/users" element={<UsersPage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </Shell>
      </DataProvider>
    </ToastProvider>
  );
}

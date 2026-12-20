import { Navigate, Route, Routes } from "react-router-dom";

import Shell from "./components/Shell";
import CreateDatabase from "./pages/CreateDatabase";
import CreateUser from "./pages/CreateUser";
import Databases from "./pages/Databases";
import Users from "./pages/Users";

export default function App() {
  return (
    <Shell>
      <Routes>
        <Route path="/" element={<Navigate to="/databases" replace />} />
        <Route path="/databases" element={<Databases />} />
        <Route path="/databases/new" element={<CreateDatabase />} />
        <Route path="/users" element={<Users />} />
        <Route path="/users/new" element={<CreateUser />} />
        <Route path="*" element={<Navigate to="/databases" replace />} />
      </Routes>
    </Shell>
  );
}

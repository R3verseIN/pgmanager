import { Link } from "react-router-dom";

export default function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: { label: string; to: string };
}) {
  return (
    <div className="empty">
      <div className="empty-title">{title}</div>
      <p className="empty-desc">{description}</p>
      {action && (
        <Link className="btn btn-primary" to={action.to}>
          {action.label}
        </Link>
      )}
    </div>
  );
}

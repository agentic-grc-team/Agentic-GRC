export default function ReadRecovery({ message, onRetry, label = "Try again", className = "" }) {
  return (
    <div className={`read-recovery ${className}`.trim()} role="alert">
      <span className="read-recovery-copy">
        <span className="read-recovery-icon" aria-hidden="true">
          !
        </span>
        <span>{message}</span>
      </span>
      {onRetry && (
        <button className="secondary-button" type="button" onClick={onRetry}>
          {label}
        </button>
      )}
    </div>
  );
}

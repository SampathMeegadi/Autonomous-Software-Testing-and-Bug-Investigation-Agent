import { Loader2 } from "lucide-react";

interface LoadingStateProps {
  message?: string;
  subtext?: string;
  minHeight?: string;
}

export function LoadingState({
  message = "Loading data...",
  subtext = "Fetching real-time state from Autonomous Testing Agent",
  minHeight = "min-h-[50vh]",
}: LoadingStateProps) {
  return (
    <div className={`flex flex-col items-center justify-center ${minHeight} p-8`}>
      <div className="relative flex items-center justify-center mb-4">
        {/* Ambient glow */}
        <div className="absolute w-12 h-12 rounded-full bg-accent/20 blur-md animate-pulse" />
        <Loader2 className="w-8 h-8 text-accent animate-spin relative z-10" />
      </div>
      <p className="text-sm font-medium text-text-primary mb-1">{message}</p>
      {subtext && <p className="text-xs text-text-muted">{subtext}</p>}
    </div>
  );
}

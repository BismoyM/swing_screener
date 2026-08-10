interface ScoreRingProps { score: number; size?: number; label?: string }
export function ScoreRing({ score, size = 64, label }: ScoreRingProps) {
  const r = (size - 8) / 2
  const circumference = 2 * Math.PI * r
  const offset = circumference - (score / 100) * circumference
  const color = score >= 70 ? '#00D4AA' : score >= 40 ? '#FFB547' : '#FF4757'
  return (
    <div className="flex flex-col items-center gap-1">
      <svg width={size} height={size}>
        <circle cx={size/2} cy={size/2} r={r} fill="none" stroke="rgba(255,255,255,0.06)" strokeWidth={6} />
        <circle cx={size/2} cy={size/2} r={r} fill="none" stroke={color} strokeWidth={6}
          strokeDasharray={circumference} strokeDashoffset={offset}
          strokeLinecap="round" transform={`rotate(-90 ${size/2} ${size/2})`} />
        <text x="50%" y="50%" textAnchor="middle" dy="0.35em" fill={color} fontSize={size/4} fontFamily="monospace" fontWeight="bold">
          {score}
        </text>
      </svg>
      {label && <span className="text-xs text-text-muted">{label}</span>}
    </div>
  )
}

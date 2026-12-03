import { RobotOutlined } from "@ant-design/icons";

export default function Brand({ compact = false }: { compact?: boolean }) {
  return (
    <div className={`brand ${compact ? "brand-compact" : ""}`}>
      <span className="brand-mark">
        <RobotOutlined />
      </span>
      {!compact && (
        <span>
          <strong>商品知识库</strong>
          <small>LangChain RAG</small>
        </span>
      )}
    </div>
  );
}

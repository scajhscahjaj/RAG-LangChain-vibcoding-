import { Collapse, Progress, Tag } from "antd";
import { FileTextOutlined } from "@ant-design/icons";
import type { Citation } from "../types";

export default function Citations({ items }: { items: Citation[] }) {
  if (!items.length) return null;
  return (
    <div className="citation-list">
      <div className="citation-title">
        <FileTextOutlined />
        本次回答引用了 {items.length} 个知识库片段
      </div>
      <Collapse
        ghost
        size="small"
        items={items.map((item) => ({
          key: item.chunk_id,
          label: (
            <div className="citation-label">
              <span className="citation-index">[{item.index}]</span>
              <strong>{item.document_title}</strong>
              <Tag bordered={false}>
                {item.page_number
                  ? `第 ${item.page_number} 页`
                  : item.sheet_name
                    ? `${item.sheet_name}${item.row_number ? ` / 第 ${item.row_number} 行` : ""}`
                    : "文本片段"}
              </Tag>
            </div>
          ),
          children: (
            <div className="citation-body">
              <p>{item.excerpt}</p>
              <div className="citation-score">
                <span>相关度</span>
                <Progress
                  percent={Math.max(1, Math.min(100, Math.round(item.score * 100)))}
                  size="small"
                  showInfo={false}
                />
              </div>
            </div>
          ),
        }))}
      />
    </div>
  );
}

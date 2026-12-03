import type { ReactNode } from "react";
import Brand from "./Brand";

export default function AuthLayout({
  title,
  subtitle,
  children,
  footer,
}: {
  title: string;
  subtitle: string;
  children: ReactNode;
  footer: ReactNode;
}) {
  return (
    <main className="auth-page">
      <section className="auth-story">
        <Brand />
        <div>
          <span className="eyebrow">KNOWLEDGE, CONNECTED</span>
          <h1>让每一次商品咨询，都有据可查。</h1>
          <p>
            基于 LangChain 的商品知识库问答系统，从文档检索到回答引用，
            让答案更准确、更透明。
          </p>
        </div>
        <div className="auth-feature-row">
          <span>多知识库</span>
          <span>混合检索</span>
          <span>来源引用</span>
        </div>
      </section>
      <section className="auth-panel">
        <div className="auth-card">
          <Brand />
          <div className="auth-heading">
            <h2>{title}</h2>
            <p>{subtitle}</p>
          </div>
          {children}
          <div className="auth-footer">{footer}</div>
        </div>
      </section>
    </main>
  );
}

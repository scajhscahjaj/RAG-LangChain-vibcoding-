import {
  AuditOutlined,
  BookOutlined,
  CloudServerOutlined,
  DeleteOutlined,
  EditOutlined,
  FileAddOutlined,
  FileTextOutlined,
  HomeOutlined,
  InboxOutlined,
  LogoutOutlined,
  ReloadOutlined,
  SafetyCertificateOutlined,
  TeamOutlined,
} from "@ant-design/icons";
import {
  Alert,
  App,
  Avatar,
  Badge,
  Button,
  Card,
  Col,
  Descriptions,
  Empty,
  Form,
  Input,
  List,
  Modal,
  Popconfirm,
  Progress,
  Row,
  Select,
  Space,
  Statistic,
  Switch,
  Table,
  Tabs,
  Tag,
  Typography,
  Upload,
} from "antd";
import type { UploadProps } from "antd";
import dayjs from "dayjs";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api";
import { useAuth } from "../auth";
import Brand from "../components/Brand";
import type { DocumentItem, KnowledgeBase, User } from "../types";

const statusMeta: Record<string, { color: string; label: string }> = {
  active: { color: "green", label: "可用" },
  processing: { color: "processing", label: "处理中" },
  queued: { color: "blue", label: "排队中" },
  failed: { color: "red", label: "失败" },
  superseded: { color: "default", label: "已被替换" },
};

export default function AdminPage() {
  const { user, logout } = useAuth();
  const { message } = App.useApp();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [selectedKb, setSelectedKb] = useState<string>();
  const [kbModalOpen, setKbModalOpen] = useState(false);
  const [editingKb, setEditingKb] = useState<KnowledgeBase | null>(null);
  const [kbForm] = Form.useForm();
  const [activeTab, setActiveTab] = useState("knowledge");

  const kbs = useQuery({
    queryKey: ["admin-kbs"],
    queryFn: api.adminKnowledgeBases,
  });
  const docs = useQuery({
    queryKey: ["admin-documents", selectedKb],
    queryFn: () => api.documents(selectedKb!),
    enabled: Boolean(selectedKb),
    refetchInterval: (query) =>
      query.state.data?.some((item) => ["queued", "processing"].includes(item.status))
        ? 2500
        : false,
  });
  const stats = useQuery({
    queryKey: ["admin-stats"],
    queryFn: api.stats,
    refetchInterval: 15_000,
  });
  const users = useQuery({
    queryKey: ["admin-users"],
    queryFn: api.users,
    enabled: activeTab === "users",
  });
  const logs = useQuery({
    queryKey: ["admin-audit"],
    queryFn: api.auditLogs,
    enabled: activeTab === "audit",
  });

  useEffect(() => {
    if (!selectedKb && kbs.data?.length) setSelectedKb(kbs.data[0].id);
  }, [kbs.data, selectedKb]);

  const openCreateKb = () => {
    setEditingKb(null);
    kbForm.resetFields();
    kbForm.setFieldsValue({ category: "商品资料" });
    setKbModalOpen(true);
  };

  const openEditKb = (kb: KnowledgeBase) => {
    setEditingKb(kb);
    kbForm.setFieldsValue({
      name: kb.name,
      category: kb.category,
      description: kb.description,
    });
    setKbModalOpen(true);
  };

  const saveKb = async (values: {
    name: string;
    category: string;
    description: string;
  }) => {
    try {
      if (editingKb) {
        await api.updateKnowledgeBase(editingKb.id, values);
        message.success("知识库已更新");
      } else {
        const created = await api.createKnowledgeBase(values);
        setSelectedKb(created.id);
        message.success("知识库已创建");
      }
      setKbModalOpen(false);
      await queryClient.invalidateQueries({ queryKey: ["admin-kbs"] });
    } catch (error) {
      message.error(error instanceof Error ? error.message : "保存失败");
    }
  };

  const removeKb = async (kb: KnowledgeBase) => {
    try {
      await api.deleteKnowledgeBase(kb.id);
      if (kb.id === selectedKb) setSelectedKb(undefined);
      message.success("知识库已删除");
      await queryClient.invalidateQueries({ queryKey: ["admin-kbs"] });
    } catch (error) {
      message.error(error instanceof Error ? error.message : "删除失败");
    }
  };

  const uploadProps: UploadProps = {
    multiple: true,
    showUploadList: false,
    accept: ".pdf,.docx,.txt,.md,.csv,.xlsx",
    beforeUpload: async (file) => {
      if (!selectedKb) {
        message.warning("请先选择知识库");
        return Upload.LIST_IGNORE;
      }
      try {
        await api.uploadDocument(selectedKb, file);
        message.success(`${file.name} 已加入索引队列`);
        await queryClient.invalidateQueries({
          queryKey: ["admin-documents", selectedKb],
        });
      } catch (error) {
        message.error(error instanceof Error ? error.message : "上传失败");
      }
      return Upload.LIST_IGNORE;
    },
  };

  const removeDocument = async (document: DocumentItem) => {
    try {
      await api.deleteDocument(document.id);
      message.success("文档已删除");
      await queryClient.invalidateQueries({
        queryKey: ["admin-documents", selectedKb],
      });
      await queryClient.invalidateQueries({ queryKey: ["admin-stats"] });
    } catch (error) {
      message.error(error instanceof Error ? error.message : "删除失败");
    }
  };

  const reindex = async (document: DocumentItem) => {
    try {
      await api.reindexDocument(document.id);
      message.success("已重新加入索引队列");
      await queryClient.invalidateQueries({
        queryKey: ["admin-documents", selectedKb],
      });
    } catch (error) {
      message.error(error instanceof Error ? error.message : "重试失败");
    }
  };

  const documentColumns = [
    {
      title: "文档",
      dataIndex: "title",
      render: (_: string, row: DocumentItem) => (
        <div className="document-title-cell">
          <FileTextOutlined />
          <span>
            <strong>{row.title}</strong>
            <small>{row.original_filename}</small>
          </span>
        </div>
      ),
    },
    {
      title: "状态",
      dataIndex: "status",
      width: 110,
      render: (status: string) => (
        <Tag color={statusMeta[status]?.color || "default"}>
          {statusMeta[status]?.label || status}
        </Tag>
      ),
    },
    { title: "版本", dataIndex: "version", width: 70 },
    { title: "片段数", dataIndex: "chunk_count", width: 80 },
    {
      title: "上传时间",
      dataIndex: "created_at",
      width: 160,
      render: (value: string) => dayjs(value).format("YYYY-MM-DD HH:mm"),
    },
    {
      title: "操作",
      width: 170,
      render: (_: unknown, row: DocumentItem) => (
        <Space>
          <Button
            size="small"
            icon={<ReloadOutlined />}
            onClick={() => reindex(row)}
            disabled={["queued", "processing"].includes(row.status)}
          >
            重建
          </Button>
          <Popconfirm
            title="删除这份文档？"
            description="相关索引和向量也会删除。"
            okText="删除"
            cancelText="取消"
            onConfirm={() => removeDocument(row)}
          >
            <Button size="small" danger icon={<DeleteOutlined />} />
          </Popconfirm>
        </Space>
      ),
    },
  ];

  const selectedKbRow = kbs.data?.find((item) => item.id === selectedKb);

  return (
    <div className="admin-shell">
      <aside className="admin-sidebar">
        <Brand />
        <nav>
          <button
            className={activeTab === "knowledge" ? "active" : ""}
            onClick={() => setActiveTab("knowledge")}
          >
            <BookOutlined /> 知识库管理
          </button>
          <button
            className={activeTab === "users" ? "active" : ""}
            onClick={() => setActiveTab("users")}
          >
            <TeamOutlined /> 用户管理
          </button>
          <button
            className={activeTab === "audit" ? "active" : ""}
            onClick={() => setActiveTab("audit")}
          >
            <AuditOutlined /> 操作审计
          </button>
        </nav>
        <div className="admin-sidebar-footer">
          <Button icon={<HomeOutlined />} block onClick={() => navigate("/chat")}>
            返回问答
          </Button>
          <Button
            icon={<LogoutOutlined />}
            block
            onClick={async () => {
              await logout();
              navigate("/login");
            }}
          >
            退出登录
          </Button>
        </div>
      </aside>
      <main className="admin-main">
        <header className="admin-header">
          <div>
            <span className="eyebrow">ADMIN WORKSPACE</span>
            <h1>知识库运营中心</h1>
          </div>
          <Space>
            <Tag icon={<SafetyCertificateOutlined />} color="green">
              {user?.username} · 管理员
            </Tag>
          </Space>
        </header>

        <Row gutter={[16, 16]} className="stats-grid">
          <Col xs={12} lg={6}>
            <Card>
              <Statistic title="注册用户" value={stats.data?.users || 0} prefix={<TeamOutlined />} />
            </Card>
          </Col>
          <Col xs={12} lg={6}>
            <Card>
              <Statistic
                title="可用文档"
                value={stats.data?.active_documents || 0}
                prefix={<FileTextOutlined />}
              />
            </Card>
          </Col>
          <Col xs={12} lg={6}>
            <Card>
              <Statistic
                title="今日问答"
                value={stats.data?.questions_today || 0}
                prefix={<InboxOutlined />}
              />
            </Card>
          </Col>
          <Col xs={12} lg={6}>
            <Card>
              <Statistic
                title="今日 Tokens"
                value={stats.data?.tokens_today || 0}
                prefix={<CloudServerOutlined />}
              />
            </Card>
          </Col>
        </Row>

        {stats.data?.provider && (
          <Alert
            className="provider-alert"
            type={stats.data.provider.configured ? "success" : "warning"}
            showIcon
            message={`AI 服务：${stats.data.provider.mode === "bailian" ? "阿里云百炼" : "演示模式"}`}
            description={
              <span>
                {stats.data.provider.message}　对话模型：
                {stats.data.provider.chat_model}　嵌入：
                {stats.data.provider.embedding_model}　重排序：
                {stats.data.provider.rerank_model}
              </span>
            }
          />
        )}

        {activeTab === "knowledge" && (
          <section className="admin-section">
            <div className="section-header">
              <div>
                <h2>知识库与文档</h2>
                <p>创建商品分类知识库，上传资料后系统会自动解析和建立索引。</p>
              </div>
              <Button type="primary" icon={<FileAddOutlined />} onClick={openCreateKb}>
                新建知识库
              </Button>
            </div>
            <Row gutter={[16, 16]}>
              <Col xs={24} xl={7}>
                <Card className="kb-list-card">
                  <List
                    dataSource={kbs.data || []}
                    locale={{ emptyText: "还没有知识库，请先创建" }}
                    renderItem={(kb) => (
                      <List.Item
                        className={`kb-list-item ${selectedKb === kb.id ? "selected" : ""}`}
                        onClick={() => setSelectedKb(kb.id)}
                        actions={[
                          <Button
                            key="edit"
                            type="text"
                            icon={<EditOutlined />}
                            onClick={(event) => {
                              event.stopPropagation();
                              openEditKb(kb);
                            }}
                          />,
                          <Popconfirm
                            key="delete"
                            title="删除整个知识库？"
                            description="其中的文档、索引和向量都会被删除。"
                            okText="删除"
                            cancelText="取消"
                            onConfirm={() => removeKb(kb)}
                          >
                            <Button
                              danger
                              type="text"
                              icon={<DeleteOutlined />}
                              onClick={(event) => event.stopPropagation()}
                            />
                          </Popconfirm>,
                        ]}
                      >
                        <List.Item.Meta
                          avatar={<Avatar icon={<BookOutlined />} />}
                          title={kb.name}
                          description={
                            <Space direction="vertical" size={2}>
                              <Tag bordered={false}>{kb.category}</Tag>
                              <span>
                                {kb.document_count} 份文档 · {kb.chunk_count} 个片段
                              </span>
                            </Space>
                          }
                        />
                      </List.Item>
                    )}
                  />
                </Card>
              </Col>
              <Col xs={24} xl={17}>
                <Card>
                  {selectedKbRow ? (
                    <>
                      <div className="document-toolbar">
                        <div>
                          <h3>{selectedKbRow.name}</h3>
                          <p>{selectedKbRow.description || "暂无描述"}</p>
                        </div>
                        <Upload {...uploadProps}>
                          <Button type="primary" icon={<InboxOutlined />}>
                            上传文档
                          </Button>
                        </Upload>
                      </div>
                      <Table
                        rowKey="id"
                        columns={documentColumns}
                        dataSource={docs.data || []}
                        loading={docs.isLoading}
                        pagination={{ pageSize: 8 }}
                        expandable={{
                          expandedRowRender: (row) =>
                            row.error_message ? (
                              <Alert type="error" showIcon message={row.error_message} />
                            ) : (
                              <span className="muted">
                                索引模型：{row.embedding_model || "尚未建立"}
                              </span>
                            ),
                          rowExpandable: () => true,
                        }}
                        scroll={{ x: 760 }}
                      />
                    </>
                  ) : (
                    <Empty description="请选择一个知识库" />
                  )}
                </Card>
              </Col>
            </Row>
          </section>
        )}

        {activeTab === "users" && (
          <section className="admin-section">
            <div className="section-header">
              <div>
                <h2>用户管理</h2>
                <p>停用账号会立即撤销该用户的所有登录会话。</p>
              </div>
            </div>
            <Card>
              <Table
                rowKey="id"
                loading={users.isLoading}
                dataSource={users.data || []}
                pagination={{ pageSize: 10 }}
                columns={[
                  { title: "用户名", dataIndex: "username" },
                  {
                    title: "角色",
                    dataIndex: "role",
                    render: (role: string) => (
                      <Tag color={role === "admin" ? "gold" : "blue"}>
                        {role === "admin" ? "管理员" : "普通用户"}
                      </Tag>
                    ),
                  },
                  {
                    title: "注册时间",
                    dataIndex: "created_at",
                    render: (value: string) => dayjs(value).format("YYYY-MM-DD HH:mm"),
                  },
                  {
                    title: "启用",
                    dataIndex: "is_active",
                    render: (value: boolean, row: User) => (
                      <Switch
                        checked={value}
                        disabled={row.role === "admin"}
                        onChange={async (checked) => {
                          try {
                            await api.setUserStatus(row.id, checked);
                            message.success(checked ? "账号已启用" : "账号已停用");
                            await users.refetch();
                          } catch (error) {
                            message.error(error instanceof Error ? error.message : "更新失败");
                          }
                        }}
                      />
                    ),
                  },
                ]}
              />
            </Card>
          </section>
        )}

        {activeTab === "audit" && (
          <section className="admin-section">
            <div className="section-header">
              <div>
                <h2>操作审计</h2>
                <p>记录知识库和账号的关键变更，不包含普通用户的聊天正文。</p>
              </div>
              <Button icon={<ReloadOutlined />} onClick={() => logs.refetch()}>
                刷新
              </Button>
            </div>
            <Card>
              <List
                loading={logs.isLoading}
                dataSource={logs.data || []}
                renderItem={(item) => (
                  <List.Item>
                    <List.Item.Meta
                      avatar={<Badge status="processing" />}
                      title={item.action}
                      description={
                        <Descriptions size="small" column={2}>
                          <Descriptions.Item label="对象">
                            {item.entity_type || "-"}
                          </Descriptions.Item>
                          <Descriptions.Item label="时间">
                            {dayjs(item.created_at).format("YYYY-MM-DD HH:mm:ss")}
                          </Descriptions.Item>
                          <Descriptions.Item label="用户">
                            {item.user_id || "系统"}
                          </Descriptions.Item>
                          <Descriptions.Item label="来源">
                            {item.ip_address || "-"}
                          </Descriptions.Item>
                        </Descriptions>
                      }
                    />
                  </List.Item>
                )}
              />
            </Card>
          </section>
        )}
      </main>
      <Modal
        title={editingKb ? "编辑知识库" : "新建知识库"}
        open={kbModalOpen}
        onCancel={() => setKbModalOpen(false)}
        onOk={() => kbForm.submit()}
        okText="保存"
        cancelText="取消"
      >
        <Form form={kbForm} layout="vertical" onFinish={saveKb}>
          <Form.Item
            name="name"
            label="知识库名称"
            rules={[{ required: true, message: "请输入名称" }]}
          >
            <Input placeholder="例如：智能手表商品资料" />
          </Form.Item>
          <Form.Item
            name="category"
            label="商品分类"
            rules={[{ required: true, message: "请输入分类" }]}
          >
            <Input placeholder="例如：数码产品" />
          </Form.Item>
          <Form.Item name="description" label="描述">
            <Input.TextArea rows={3} placeholder="说明这个知识库包含哪些资料" />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}

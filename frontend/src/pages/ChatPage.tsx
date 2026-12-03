import {
  DeleteOutlined,
  EditOutlined,
  FileSearchOutlined,
  LogoutOutlined,
  LikeOutlined,
  DislikeOutlined,
  MenuOutlined,
  MessageOutlined,
  PlusOutlined,
  SafetyCertificateOutlined,
  SendOutlined,
  SettingOutlined,
  TeamOutlined,
} from "@ant-design/icons";
import {
  Alert,
  App,
  Avatar,
  Button,
  Drawer,
  Dropdown,
  Empty,
  Form,
  Input,
  List,
  Modal,
  Select,
  Space,
  Spin,
  Tag,
  Tooltip,
} from "antd";
import dayjs from "dayjs";
import { useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api, ApiError, streamChat } from "../api";
import { useAuth } from "../auth";
import Brand from "../components/Brand";
import Citations from "../components/Citations";
import type { ChatMessage, Conversation } from "../types";

export default function ChatPage() {
  const { user, logout, changePassword } = useAuth();
  const { message } = App.useApp();
  const navigate = useNavigate();
  const { conversationId } = useParams();
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState<string | undefined>(conversationId);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [selectedKb, setSelectedKb] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [status, setStatus] = useState("");
  const [loadingMessages, setLoadingMessages] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [passwordForm] = Form.useForm();
  const bottomRef = useRef<HTMLDivElement>(null);

  const kbsQuery = useQuery({
    queryKey: ["knowledge-bases"],
    queryFn: api.knowledgeBases,
  });

  const loadConversations = async () => {
    const items = await api.conversations();
    setConversations(items);
    return items;
  };

  useEffect(() => {
    loadConversations().catch((error) =>
      message.error(error instanceof Error ? error.message : "加载会话失败"),
    );
  }, []);

  useEffect(() => {
    if (!activeId) {
      setMessages([]);
      setSelectedKb(null);
      return;
    }
    setLoadingMessages(true);
    Promise.all([api.messages(activeId), api.conversations()])
      .then(([items, rows]) => {
        setMessages(items);
        setConversations(rows);
        const conversation = rows.find((item) => item.id === activeId);
        setSelectedKb(conversation?.knowledge_base_id || null);
      })
      .catch((error) => message.error(error.message))
      .finally(() => setLoadingMessages(false));
  }, [activeId]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, status]);

  const chooseConversation = (id: string) => {
    setActiveId(id);
    navigate(`/chat/${id}`);
    setDrawerOpen(false);
  };

  const createConversation = async (): Promise<Conversation | null> => {
    try {
      const created = await api.createConversation(selectedKb);
      const rows = await loadConversations();
      setConversations(rows);
      chooseConversation(created.id);
      return created;
    } catch (error) {
      message.error(error instanceof Error ? error.message : "创建会话失败");
      return null;
    }
  };

  const updateKb = async (value: string | null) => {
    setSelectedKb(value);
    if (!activeId) return;
    const conversation = conversations.find((item) => item.id === activeId);
    if (!conversation) return;
    try {
      await api.updateConversation(activeId, {
        title: conversation.title,
        knowledge_base_id: value,
      });
      setConversations(await loadConversations());
      message.success("本会话的检索范围已更新");
    } catch (error) {
      message.error(error instanceof Error ? error.message : "更新范围失败");
    }
  };

  const renameConversation = (conversation: Conversation) => {
    let nextTitle = conversation.title;
    Modal.confirm({
      title: "重命名会话",
      content: (
        <Input
          defaultValue={conversation.title}
          onChange={(event) => {
            nextTitle = event.target.value;
          }}
        />
      ),
      okText: "保存",
      cancelText: "取消",
      onOk: async () => {
        if (!nextTitle.trim()) return;
        await api.updateConversation(conversation.id, {
          title: nextTitle.trim(),
          knowledge_base_id: conversation.knowledge_base_id,
        });
        setConversations(await loadConversations());
      },
    });
  };

  const removeConversation = (conversation: Conversation) => {
    Modal.confirm({
      title: "删除会话",
      content: "聊天记录将被永久删除，无法恢复。",
      okText: "删除",
      okButtonProps: { danger: true },
      cancelText: "取消",
      onOk: async () => {
        await api.deleteConversation(conversation.id);
        if (conversation.id === activeId) {
          setActiveId(undefined);
          navigate("/chat");
        }
        setConversations(await loadConversations());
      },
    });
  };

  const submit = async () => {
    const question = draft.trim();
    if (!question || sending) return;
    setDraft("");
    setSending(true);
    setStatus("正在提交问题");
    const localUser: ChatMessage = {
      id: `local-user-${Date.now()}`,
      role: "user",
      content: question,
      citations: [],
      status: "complete",
      created_at: new Date().toISOString(),
    };
    const localAssistant: ChatMessage = {
      id: `local-assistant-${Date.now()}`,
      role: "assistant",
      content: "",
      citations: [],
      status: "streaming",
      created_at: new Date().toISOString(),
    };
    setMessages((items) => [...items, localUser, localAssistant]);
    try {
      await streamChat(
        {
          conversation_id: activeId,
          question,
          knowledge_base_id: selectedKb,
        },
        {
          onStatus: setStatus,
          onCitations: (citations) =>
            setMessages((items) =>
              items.map((item) =>
                item.id === localAssistant.id ? { ...item, citations } : item,
              ),
            ),
          onToken: (token) =>
            setMessages((items) =>
              items.map((item) =>
                item.id === localAssistant.id
                  ? { ...item, content: item.content + token }
                  : item,
              ),
            ),
          onDone: (payload) => {
            setMessages((items) =>
              items.map((item) =>
                item.id === localAssistant.id
                  ? { ...item, id: payload.message_id, status: "complete" }
                  : item,
              ),
            );
            if (!activeId) {
              setActiveId(payload.conversation_id);
              navigate(`/chat/${payload.conversation_id}`, { replace: true });
            }
            loadConversations();
          },
          onError: (errorMessage) => {
            setMessages((items) =>
              items.map((item) =>
                item.id === localAssistant.id
                  ? {
                      ...item,
                      content: item.content || errorMessage,
                      status: "error",
                    }
                  : item,
              ),
            );
          },
        },
      );
    } catch (error) {
      const text =
        error instanceof ApiError ? error.message : "无法连接问答服务，请稍后重试";
      setMessages((items) =>
        items.map((item) =>
          item.id === localAssistant.id
            ? { ...item, content: text, status: "error" }
            : item,
        ),
      );
    } finally {
      setStatus("");
      setSending(false);
    }
  };

  const feedback = async (item: ChatMessage, rating: "up" | "down") => {
    try {
      await api.feedback(item.id, rating);
      setMessages((items) =>
        items.map((row) => (row.id === item.id ? { ...row, feedback: rating } : row)),
      );
      message.success("感谢你的反馈");
    } catch (error) {
      message.error(error instanceof Error ? error.message : "反馈提交失败");
    }
  };

  const submitPassword = async (values: {
    current: string;
    next: string;
  }) => {
    try {
      await changePassword(values.current, values.next);
      message.success("密码已修改，请重新登录");
      navigate("/login", { replace: true });
    } catch (error) {
      message.error(error instanceof Error ? error.message : "修改密码失败");
    }
  };

  const sidebar = (
    <div className="chat-sidebar-inner">
      <div className="sidebar-brand">
        <Brand />
      </div>
      <Button
        type="primary"
        icon={<PlusOutlined />}
        block
        onClick={createConversation}
        className="new-chat-button"
      >
        新建会话
      </Button>
      <div className="sidebar-section-label">历史会话</div>
      <div className="conversation-list">
        {conversations.map((conversation) => (
          <div
            key={conversation.id}
            className={`conversation-item ${activeId === conversation.id ? "active" : ""}`}
            onClick={() => chooseConversation(conversation.id)}
          >
            <MessageOutlined />
            <div className="conversation-copy">
              <strong>{conversation.title}</strong>
              <span>{conversation.last_message || "暂无消息"}</span>
            </div>
            <Dropdown
              trigger={["click"]}
              menu={{
                items: [
                  { key: "rename", label: "重命名", icon: <EditOutlined /> },
                  { key: "delete", label: "删除", icon: <DeleteOutlined />, danger: true },
                ],
                onClick: ({ key, domEvent }) => {
                  domEvent.stopPropagation();
                  if (key === "rename") renameConversation(conversation);
                  if (key === "delete") removeConversation(conversation);
                },
              }}
            >
              <Button
                type="text"
                size="small"
                icon={<SettingOutlined />}
                onClick={(event) => event.stopPropagation()}
              />
            </Dropdown>
          </div>
        ))}
        {!conversations.length && (
          <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="还没有历史会话" />
        )}
      </div>
      <div className="sidebar-user">
        <Avatar>{user?.username.slice(0, 1).toUpperCase()}</Avatar>
        <div>
          <strong>{user?.username}</strong>
          <span>{user?.role === "admin" ? "管理员" : "普通用户"}</span>
        </div>
        <Dropdown
          trigger={["click"]}
          menu={{
            items: [
              ...(user?.role === "admin"
                ? [{ key: "admin", label: "知识库管理", icon: <SafetyCertificateOutlined /> }]
                : []),
              { key: "password", label: "修改密码", icon: <SettingOutlined /> },
              { key: "logout", label: "退出登录", icon: <LogoutOutlined />, danger: true },
            ],
            onClick: async ({ key }) => {
              if (key === "admin") navigate("/admin");
              if (key === "password") setSettingsOpen(true);
              if (key === "logout") {
                await logout();
                navigate("/login");
              }
            },
          }}
        >
          <Button type="text" icon={<SettingOutlined />} />
        </Dropdown>
      </div>
    </div>
  );

  const activeConversation = conversations.find((item) => item.id === activeId);
  const kbOptions = [
    { value: "__all__", label: "全部知识库" },
    ...(kbsQuery.data || []).map((kb) => ({
      value: kb.id,
      label: `${kb.category} · ${kb.name}`,
    })),
  ];

  return (
    <div className="chat-shell">
      <aside className="chat-sidebar">{sidebar}</aside>
      <Drawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        placement="left"
        width={288}
        styles={{ body: { padding: 0 } }}
      >
        {sidebar}
      </Drawer>
      <main className="chat-main">
        <header className="chat-header">
          <div className="header-title">
            <Button
              className="mobile-menu"
              type="text"
              icon={<MenuOutlined />}
              onClick={() => setDrawerOpen(true)}
            />
            <div>
              <h2>{activeConversation?.title || "知识库问答"}</h2>
              <span>答案严格来自管理员维护的商品资料</span>
            </div>
          </div>
          <div className="kb-picker">
            <FileSearchOutlined />
            <Select
              value={selectedKb || "__all__"}
              options={kbOptions}
              onChange={(value) => updateKb(value === "__all__" ? null : value)}
              disabled={sending}
              popupMatchSelectWidth={false}
            />
          </div>
        </header>
        {user?.role === "admin" && (
          <div className="admin-link-bar">
            <TeamOutlined />
            你是管理员，可进入
            <Button type="link" size="small" onClick={() => navigate("/admin")}>
              知识库后台
            </Button>
            上传或更新商品资料。
          </div>
        )}
        {user?.must_change_password && (
          <Alert
            type="warning"
            banner
            showIcon
            message="当前仍使用初始密码，请在右下角账号菜单中及时修改。"
          />
        )}
        <section className="message-area">
          {loadingMessages ? (
            <div className="center-screen">
              <Spin tip="正在加载历史消息..." />
            </div>
          ) : !messages.length ? (
            <div className="welcome-panel">
              <span className="welcome-orbit">
                <MessageOutlined />
              </span>
              <h1>今天想了解哪件商品？</h1>
              <p>我会先检索商品知识库，再给出带来源引用的回答。</p>
              <div className="prompt-grid">
                {[
                  "这款商品有哪些核心参数？",
                  "不同型号之间有什么区别？",
                  "商品的售后和保修政策是什么？",
                ].map((text) => (
                  <button key={text} onClick={() => setDraft(text)}>
                    {text}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="message-list">
              {messages.map((item) => (
                <article key={item.id} className={`message-row ${item.role}`}>
                  <Avatar className="message-avatar">
                    {item.role === "assistant"
                      ? "AI"
                      : user?.username.slice(0, 1).toUpperCase()}
                  </Avatar>
                  <div className="message-content">
                    <div className="message-meta">
                      <strong>{item.role === "assistant" ? "知识库助手" : user?.username}</strong>
                      <span>{dayjs(item.created_at).format("MM-DD HH:mm")}</span>
                    </div>
                    {item.role === "assistant" && item.status === "error" && (
                      <Alert type="error" showIcon message={item.content} />
                    )}
                    {item.content && item.status !== "error" && (
                      <div className="answer-copy">{item.content}</div>
                    )}
                    {item.status === "streaming" && !item.content && (
                      <div className="typing-indicator">
                        <span />
                        <span />
                        <span />
                      </div>
                    )}
                    <Citations items={item.citations} />
                    {item.role === "assistant" &&
                      item.status === "complete" &&
                      item.id &&
                      !item.id.startsWith("local-") && (
                        <Space className="feedback-row">
                          <span>这个回答有帮助吗？</span>
                          <Tooltip title="有帮助">
                            <Button
                              size="small"
                              type={item.feedback === "up" ? "primary" : "text"}
                              icon={<LikeOutlined />}
                              onClick={() => feedback(item, "up")}
                            />
                          </Tooltip>
                          <Tooltip title="没有帮助">
                            <Button
                              size="small"
                              danger={item.feedback === "down"}
                              type={item.feedback === "down" ? "primary" : "text"}
                              icon={<DislikeOutlined />}
                              onClick={() => feedback(item, "down")}
                            />
                          </Tooltip>
                        </Space>
                      )}
                  </div>
                </article>
              ))}
              <div ref={bottomRef} />
            </div>
          )}
        </section>
        <footer className="composer-wrap">
          {status && (
            <div className="stream-status">
              <Spin size="small" /> {status}
            </div>
          )}
          <div className="composer">
            <Input.TextArea
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              onPressEnter={(event) => {
                if (!event.shiftKey) {
                  event.preventDefault();
                  submit();
                }
              }}
              placeholder="输入商品问题，Enter 发送，Shift + Enter 换行"
              autoSize={{ minRows: 1, maxRows: 5 }}
              disabled={sending}
            />
            <Button
              type="primary"
              icon={<SendOutlined />}
              onClick={submit}
              loading={sending}
              disabled={!draft.trim()}
            />
          </div>
          <p>回答由模型生成，请以引用的知识库原文为准。</p>
        </footer>
      </main>
      <Modal
        title="修改密码"
        open={settingsOpen}
        footer={null}
        onCancel={() => setSettingsOpen(false)}
      >
        <Alert
          type="info"
          showIcon
          message="修改成功后需要重新登录，其他设备上的登录也会失效。"
          className="form-alert"
        />
        <Form form={passwordForm} layout="vertical" onFinish={submitPassword}>
          <Form.Item
            name="current"
            label="当前密码"
            rules={[{ required: true, message: "请输入当前密码" }]}
          >
            <Input.Password />
          </Form.Item>
          <Form.Item
            name="next"
            label="新密码"
            rules={[
              { required: true, message: "请输入新密码" },
              { min: 8, message: "新密码至少 8 个字符" },
            ]}
          >
            <Input.Password />
          </Form.Item>
          <Button type="primary" htmlType="submit" block>
            确认修改
          </Button>
        </Form>
      </Modal>
    </div>
  );
}

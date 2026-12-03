import { useState } from "react";
import { Alert, Button, Form, Input, Typography } from "antd";
import { LockOutlined, UserOutlined } from "@ant-design/icons";
import { Link, Navigate, useNavigate } from "react-router-dom";
import { useAuth } from "../auth";
import AuthLayout from "../components/AuthLayout";

export default function LoginPage() {
  const { user, login } = useAuth();
  const navigate = useNavigate();
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  if (user) return <Navigate to={user.role === "admin" ? "/admin" : "/chat"} replace />;

  const submit = async (values: { username: string; password: string }) => {
    setSubmitting(true);
    setError("");
    try {
      await login(values.username.trim(), values.password);
      navigate("/chat", { replace: true });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "登录失败");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AuthLayout
      title="欢迎回来"
      subtitle="登录后继续你的商品知识问答"
      footer={
        <>
          还没有账号？<Link to="/register">立即注册</Link>
        </>
      }
    >
      {error && <Alert type="error" showIcon message={error} className="form-alert" />}
      <Form layout="vertical" size="large" onFinish={submit}>
        <Form.Item
          label="用户名"
          name="username"
          rules={[{ required: true, message: "请输入用户名" }]}
        >
          <Input prefix={<UserOutlined />} placeholder="请输入用户名" autoFocus />
        </Form.Item>
        <Form.Item
          label="密码"
          name="password"
          rules={[{ required: true, message: "请输入密码" }]}
        >
          <Input.Password prefix={<LockOutlined />} placeholder="请输入密码" />
        </Form.Item>
        <Button type="primary" htmlType="submit" loading={submitting} block>
          登录
        </Button>
      </Form>
      <Typography.Paragraph className="admin-hint">
        初始管理员：admin / 123456，首次登录后请及时修改密码。
      </Typography.Paragraph>
    </AuthLayout>
  );
}

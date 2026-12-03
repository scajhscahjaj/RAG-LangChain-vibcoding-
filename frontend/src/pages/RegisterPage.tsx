import { useState } from "react";
import { Alert, Button, Form, Input } from "antd";
import { LockOutlined, UserOutlined } from "@ant-design/icons";
import { Link, Navigate, useNavigate } from "react-router-dom";
import { useAuth } from "../auth";
import AuthLayout from "../components/AuthLayout";

export default function RegisterPage() {
  const { user, register } = useAuth();
  const navigate = useNavigate();
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  if (user) return <Navigate to="/chat" replace />;

  const submit = async (values: {
    username: string;
    password: string;
    confirm: string;
  }) => {
    setSubmitting(true);
    setError("");
    try {
      await register(values.username.trim(), values.password);
      navigate("/chat", { replace: true });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "注册失败");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AuthLayout
      title="创建账号"
      subtitle="注册后即可使用企业商品知识库问答"
      footer={
        <>
          已有账号？<Link to="/login">返回登录</Link>
        </>
      }
    >
      {error && <Alert type="error" showIcon message={error} className="form-alert" />}
      <Form layout="vertical" size="large" onFinish={submit}>
        <Form.Item
          label="用户名"
          name="username"
          rules={[
            { required: true, message: "请输入用户名" },
            { min: 3, message: "用户名至少 3 个字符" },
          ]}
        >
          <Input prefix={<UserOutlined />} placeholder="字母、数字或中文" autoFocus />
        </Form.Item>
        <Form.Item
          label="密码"
          name="password"
          rules={[
            { required: true, message: "请输入密码" },
            { min: 8, message: "密码至少 8 个字符" },
          ]}
        >
          <Input.Password prefix={<LockOutlined />} placeholder="至少 8 个字符" />
        </Form.Item>
        <Form.Item
          label="确认密码"
          name="confirm"
          dependencies={["password"]}
          rules={[
            { required: true, message: "请再次输入密码" },
            ({ getFieldValue }) => ({
              validator(_, value) {
                return !value || getFieldValue("password") === value
                  ? Promise.resolve()
                  : Promise.reject(new Error("两次输入的密码不一致"));
              },
            }),
          ]}
        >
          <Input.Password prefix={<LockOutlined />} placeholder="再次输入密码" />
        </Form.Item>
        <Button type="primary" htmlType="submit" loading={submitting} block>
          注册并登录
        </Button>
      </Form>
    </AuthLayout>
  );
}

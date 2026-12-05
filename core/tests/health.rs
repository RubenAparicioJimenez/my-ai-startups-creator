//! In-process tests of the HTTP routes. No port is bound.

use axum::body::Body;
use axum::http::{Method, Request, StatusCode, header};
use http_body_util::BodyExt;
use tower::ServiceExt;

async fn send(method: Method, uri: &str) -> axum::response::Response {
    let request = Request::builder()
        .method(method)
        .uri(uri)
        .body(Body::empty())
        .unwrap();
    factory_core::app().oneshot(request).await.unwrap()
}

#[tokio::test]
async fn get_health_returns_ok_payload() {
    let response = send(Method::GET, "/health").await;

    assert_eq!(response.status(), StatusCode::OK);
    assert_eq!(
        response.headers().get(header::CONTENT_TYPE).unwrap(),
        "application/json"
    );

    let body = response.into_body().collect().await.unwrap().to_bytes();
    let expected = format!(
        r#"{{"status":"ok","service":"factory-core","version":"{}"}}"#,
        env!("CARGO_PKG_VERSION")
    );
    assert_eq!(std::str::from_utf8(&body).unwrap(), expected);
}

#[tokio::test]
async fn post_health_returns_method_not_allowed() {
    let response = send(Method::POST, "/health").await;

    assert_eq!(response.status(), StatusCode::METHOD_NOT_ALLOWED);
}

#[tokio::test]
async fn head_health_returns_ok_without_body() {
    let response = send(Method::HEAD, "/health").await;

    assert_eq!(response.status(), StatusCode::OK);
    let body = response.into_body().collect().await.unwrap().to_bytes();
    assert!(body.is_empty());
}

#[tokio::test]
async fn unknown_path_returns_not_found() {
    let response = send(Method::GET, "/does-not-exist").await;

    assert_eq!(response.status(), StatusCode::NOT_FOUND);
}

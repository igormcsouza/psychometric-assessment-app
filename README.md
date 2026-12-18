# Psychometric Assessment App

## Run with Docker

```bash
docker compose up --build
```

Then open:
- Frontend: http://localhost:3033
- Backend: http://localhost:8033

## OpenAI insights

Create a root `.env` file from `.env.example` and add your `OPENAI_API_KEY` to enable AI-powered personality insights on the backend. When no key is configured, the API falls back to deterministic trait summaries.

## Deploying the AWS Backend from Scratch (Optional Showcase)

No AWS resources or deployment workflows are active by default. Because [`backend/lambda_function.py`](backend/lambda_function.py) exposes an AWS Lambda ASGI handler via [Mangum](https://github.com/Kludex/mangum) (`lambda_function.handler`) and [`backend/app/services/ssm.py`](backend/app/services/ssm.py) loads secrets from AWS Systems Manager (SSM) Parameter Store, you can spin up the serverless backend (Lambda + public Function URL + CloudWatch Logs + IAM role) from scratch whenever you want to showcase it.

### Prerequisites

- AWS CLI v2 authenticated to your target AWS account
- [`uv`](https://docs.astral.sh/uv/) and `zip` installed locally

Set your deployment variables:

```bash
export AWS_REGION="sa-east-1"
export STACK_NAME="psychometric-assessment-backend"
export SSM_PARAM_NAME="/psychometric-assessment/openai-api-key"
```

### 1. Store the OpenAI API key in SSM Parameter Store

The Lambda reads `OPENAI_API_KEY_SSM_PARAM` as a decrypted `SecureString` at cold start and caches it in memory so the raw OpenAI key is never stored in plaintext Lambda environment variables:

```bash
aws ssm put-parameter \
  --region "$AWS_REGION" \
  --name "$SSM_PARAM_NAME" \
  --type SecureString \
  --value "sk-your-openai-api-key" \
  --overwrite
```

> If you skip creating the parameter, the Lambda still runs and automatically falls back to deterministic assessment summaries.

### 2. Build the Lambda deployment package (`python3.11`, `x86_64`)

From the repository root, bundle the FastAPI app, Mangum entrypoint, and Linux `x86_64` wheels into `backend/backend-lambda.zip`:

```bash
(
  cd backend
  rm -rf package backend-lambda.zip requirements.txt
  uv export --frozen --no-dev --no-hashes --no-emit-project -o requirements.txt
  uv pip install \
    --python-version 3.11 \
    --python-platform x86_64-manylinux2014 \
    --target package \
    -r requirements.txt
  cp -R app lambda_function.py package/
  (cd package && zip -qr ../backend-lambda.zip .)
)
```

### 3. Deploy the CloudFormation stack (IAM Role, Log Group, Lambda & Function URL)

Write a self-contained CloudFormation template and deploy it:

```bash
cat <<'EOF' > /tmp/psychometric-backend-cfn.yaml
AWSTemplateFormatVersion: "2010-09-09"
Description: Psychometric assessment backend (Lambda + public Function URL).

Parameters:
  OpenAIApiKeyParamName:
    Type: String
    Default: /psychometric-assessment/openai-api-key
    AllowedPattern: ^/.*
  OpenAIModel:
    Type: String
    Default: gpt-5.5
  OpenAITimeoutSeconds:
    Type: String
    Default: "15"

Resources:
  LogGroup:
    Type: AWS::Logs::LogGroup
    Properties:
      LogGroupName: /aws/lambda/psychometric-assessment-backend
      RetentionInDays: 30

  Role:
    Type: AWS::IAM::Role
    Properties:
      AssumeRolePolicyDocument:
        Version: "2012-10-17"
        Statement:
          - Effect: Allow
            Principal:
              Service: lambda.amazonaws.com
            Action: sts:AssumeRole
      Policies:
        - PolicyName: logs
          PolicyDocument:
            Version: "2012-10-17"
            Statement:
              - Effect: Allow
                Action:
                  - logs:CreateLogStream
                  - logs:PutLogEvents
                Resource: !Sub "${LogGroup.Arn}:*"
        - PolicyName: ssm-openai-api-key
          PolicyDocument:
            Version: "2012-10-17"
            Statement:
              - Effect: Allow
                Action: ssm:GetParameter
                Resource: !Sub "arn:${AWS::Partition}:ssm:${AWS::Region}:${AWS::AccountId}:parameter${OpenAIApiKeyParamName}"
              - Effect: Allow
                Action: kms:Decrypt
                Resource: "*"
                Condition:
                  StringEquals:
                    kms:ViaService: !Sub "ssm.${AWS::Region}.amazonaws.com"

  Function:
    Type: AWS::Lambda::Function
    DependsOn: LogGroup
    Properties:
      FunctionName: psychometric-assessment-backend
      Runtime: python3.11
      Handler: lambda_function.handler
      Architectures:
        - x86_64
      MemorySize: 128
      Timeout: 30
      Role: !GetAtt Role.Arn
      Environment:
        Variables:
          OPENAI_API_KEY_SSM_PARAM: !Ref OpenAIApiKeyParamName
          OPENAI_MODEL: !Ref OpenAIModel
          OPENAI_TIMEOUT_SECONDS: !Ref OpenAITimeoutSeconds
          DEBUG: "false"
      Code:
        ZipFile: |
          def handler(event, context):
              return {"statusCode": 503, "body": "code not deployed yet"}

  Url:
    Type: AWS::Lambda::Url
    Properties:
      TargetFunctionArn: !GetAtt Function.Arn
      AuthType: NONE

  UrlInvokeUrl:
    Type: AWS::Lambda::Permission
    Properties:
      FunctionName: !Ref Function
      Action: lambda:InvokeFunctionUrl
      Principal: "*"
      FunctionUrlAuthType: NONE

  UrlInvoke:
    Type: AWS::Lambda::Permission
    Properties:
      FunctionName: !Ref Function
      Action: lambda:InvokeFunction
      Principal: "*"
      InvokedViaFunctionUrl: true

Outputs:
  FunctionUrl:
    Value: !GetAtt Url.FunctionUrl
EOF

aws cloudformation deploy \
  --region "$AWS_REGION" \
  --stack-name "$STACK_NAME" \
  --template-file /tmp/psychometric-backend-cfn.yaml \
  --capabilities CAPABILITY_IAM \
  --no-fail-on-empty-changeset \
  --parameter-overrides \
    "OpenAIApiKeyParamName=$SSM_PARAM_NAME" \
    "OpenAIModel=gpt-5.5" \
    "OpenAITimeoutSeconds=15"
```

### 4. Upload the Lambda code and connect the frontend

Push `backend/backend-lambda.zip` to the function and retrieve its public Function URL:

```bash
aws lambda update-function-code \
  --region "$AWS_REGION" \
  --function-name "$STACK_NAME" \
  --zip-file fileb://backend/backend-lambda.zip > /dev/null

aws lambda wait function-updated \
  --region "$AWS_REGION" \
  --function-name "$STACK_NAME"

FUNCTION_URL=$(aws cloudformation describe-stacks \
  --region "$AWS_REGION" \
  --stack-name "$STACK_NAME" \
  --query 'Stacks[0].Outputs[?OutputKey==`FunctionUrl`].OutputValue' \
  --output text)

echo "Function URL: $FUNCTION_URL"
curl -fsSL "${FUNCTION_URL}openapi.json" | head -c 200
```

Point the Next.js frontend at the deployed backend by setting `NEXT_PUBLIC_ASSESSMENT_API_URL` (for example in Vercel project environment variables or at build time) to `$FUNCTION_URL` (without or with trailing slash; the client normalizes it before calling `POST /assessment`).

### 5. Optional: GitHub Actions OIDC IAM Role (CI/CD without static AWS keys)

If you want to automate deployments from GitHub Actions instead of running the AWS CLI locally, use OpenID Connect (OIDC) rather than long-lived `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` secrets:

1. In IAM, create (if not already present) an OIDC identity provider for `https://token.actions.githubusercontent.com` with audience `sts.amazonaws.com`.
2. Create an IAM role trusting that OIDC provider, restricted to your repository and branch:
   ```json
   {
     "Version": "2012-10-17",
     "Statement": [
       {
         "Effect": "Allow",
         "Principal": {
           "Federated": "arn:aws:iam::<AWS_ACCOUNT_ID>:oidc-provider/token.actions.githubusercontent.com"
         },
         "Action": "sts:AssumeRoleWithWebIdentity",
         "Condition": {
           "StringEquals": {
             "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
             "token.actions.githubusercontent.com:sub": "repo:<GITHUB_OWNER>/psychometric-assessment-app:ref:refs/heads/main"
           }
         }
       }
     ]
   }
   ```
3. Attach a least-privilege inline policy scoped to this stack:
   ```json
   {
     "Version": "2012-10-17",
     "Statement": [
       {
         "Effect": "Allow",
         "Action": "cloudformation:*",
         "Resource": "arn:aws:cloudformation:<AWS_REGION>:<AWS_ACCOUNT_ID>:stack/psychometric-assessment-backend/*"
       },
       {
         "Effect": "Allow",
         "Action": "cloudformation:GetTemplateSummary",
         "Resource": "*"
       },
       {
         "Effect": "Allow",
         "Action": [
           "lambda:CreateFunction",
           "lambda:DeleteFunction",
           "lambda:GetFunction",
           "lambda:GetFunctionConfiguration",
           "lambda:UpdateFunctionCode",
           "lambda:UpdateFunctionConfiguration",
           "lambda:TagResource",
           "lambda:UntagResource",
           "lambda:ListTags",
           "lambda:CreateFunctionUrlConfig",
           "lambda:DeleteFunctionUrlConfig",
           "lambda:GetFunctionUrlConfig",
           "lambda:UpdateFunctionUrlConfig",
           "lambda:AddPermission",
           "lambda:RemovePermission",
           "lambda:GetPolicy"
         ],
         "Resource": "arn:aws:lambda:<AWS_REGION>:<AWS_ACCOUNT_ID>:function:psychometric-assessment-backend"
       },
       {
         "Effect": "Allow",
         "Action": [
           "logs:CreateLogGroup",
           "logs:DeleteLogGroup",
           "logs:PutRetentionPolicy",
           "logs:TagResource",
           "logs:UntagResource",
           "logs:ListTagsForResource"
         ],
         "Resource": "arn:aws:logs:<AWS_REGION>:<AWS_ACCOUNT_ID>:log-group:/aws/lambda/psychometric-assessment-backend*"
       },
       {
         "Effect": "Allow",
         "Action": "logs:DescribeLogGroups",
         "Resource": "*"
       },
       {
         "Effect": "Allow",
         "Action": [
           "iam:CreateRole",
           "iam:DeleteRole",
           "iam:GetRole",
           "iam:PassRole",
           "iam:PutRolePolicy",
           "iam:DeleteRolePolicy",
           "iam:GetRolePolicy",
           "iam:TagRole",
           "iam:UntagRole"
         ],
         "Resource": "arn:aws:iam::<AWS_ACCOUNT_ID>:role/psychometric-assessment-backend-*"
       }
     ]
   }
   ```
4. Assume the role in a workflow with `aws-actions/configure-aws-credentials` (pinned to a full commit SHA) and `permissions: { contents: read, id-token: write }`.

### 6. Tear down when finished

Delete the CloudFormation stack (removes the Lambda function, Function URL, IAM execution role, and CloudWatch log group) and optionally delete the SSM parameter:

```bash
aws cloudformation delete-stack --region "$AWS_REGION" --stack-name "$STACK_NAME"
aws cloudformation wait stack-delete-complete --region "$AWS_REGION" --stack-name "$STACK_NAME"

# Optional: remove the stored OpenAI key parameter
aws ssm delete-parameter --region "$AWS_REGION" --name "$SSM_PARAM_NAME"
```

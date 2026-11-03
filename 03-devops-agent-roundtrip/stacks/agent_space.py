"""The Agent Space stack: an AWS DevOps Agent Space, its two roles, and this account as monitored.

    npx aws-cdk deploy COP404-AgentSpace

Chapter 02 needs an Agent Space that already exists. This stack creates one, so an
empty account can run both chapters. DevOps Agent assumes two roles here:

    agent_role       reads your resources during an investigation
    operator_role    serves the operator web app

Both trust aidevops.amazonaws.com on the condition `...:agentspace/*`. The third role,
in stacks/specialist.py, lets DevOps Agent call the specialist, and its condition is
`...:service/*`.
"""

from aws_cdk import Aws, CfnOutput, CfnResource, Stack
from aws_cdk import aws_iam as iam
from constructs import Construct


class AgentSpaceStack(Stack):
    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        agent_space_name: str = "COP404-RIV26-Demo",
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # A wildcard, because the roles are created before the Agent Space and its ARN.
        agent_space_arn_pattern = (
            f"arn:{Aws.PARTITION}:aidevops:{self.region}:{self.account}:agentspace/*"
        )

        trusted_by_devops_agent = iam.ServicePrincipal(
            "aidevops.amazonaws.com",
            conditions={
                "StringEquals": {"aws:SourceAccount": self.account},
                "ArnLike": {"aws:SourceArn": agent_space_arn_pattern},
            },
        )

        # What the agent may read during an investigation.
        self.agent_role = iam.Role(
            self,
            "AgentRole",
            assumed_by=trusted_by_devops_agent,
            description="Assumed by AWS DevOps Agent to read resources during investigations",
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name("AIDevOpsAgentAccessPolicy")
            ],
            inline_policies={
                # The telemetry that the investigation reads, named in full.
                "CloudWatchRead": iam.PolicyDocument(
                    statements=[
                        iam.PolicyStatement(
                            sid="CloudWatchRead",
                            effect=iam.Effect.ALLOW,
                            actions=[
                                "cloudwatch:GetMetricData",
                                "cloudwatch:DescribeAlarms",
                                "cloudwatch:ListMetrics",
                                "logs:FilterLogEvents",
                                "logs:DescribeLogGroups",
                                "logs:StartQuery",
                                "logs:GetQueryResults",
                            ],
                            resources=["*"],
                        )
                    ]
                ),
                # The agent discovers topology with Resource Explorer, which needs its
                # service-linked role. Without it, discovery returns nothing.
                "ResourceExplorerSlr": iam.PolicyDocument(
                    statements=[
                        iam.PolicyStatement(
                            sid="ResourceExplorerSlr",
                            effect=iam.Effect.ALLOW,
                            actions=["iam:CreateServiceLinkedRole"],
                            resources=[
                                f"arn:{Aws.PARTITION}:iam::*:role/aws-service-role/"
                                "resource-explorer-2.amazonaws.com/*"
                            ],
                            conditions={
                                "StringEquals": {
                                    "iam:AWSServiceName": "resource-explorer-2.amazonaws.com"
                                }
                            },
                        )
                    ]
                ),
            },
        )

        # The operator web app.
        self.operator_role = iam.Role(
            self,
            "OperatorAppRole",
            assumed_by=trusted_by_devops_agent,
            description="Assumed by AWS DevOps Agent to serve the operator web app",
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name(
                    "AIDevOpsOperatorAppAccessPolicy"
                ),
                iam.ManagedPolicy.from_aws_managed_policy_name("AIDevOpsAgentFullAccess"),
            ],
        )

        # The console passes audit context as session tags, so the web app needs
        # sts:TagSession as well as sts:AssumeRole to sign in.
        self.operator_role.assume_role_policy.add_statements(
            iam.PolicyStatement(
                sid="AllowTagSession",
                effect=iam.Effect.ALLOW,
                actions=["sts:TagSession"],
                principals=[iam.ServicePrincipal("aidevops.amazonaws.com")],
                conditions={
                    "StringEquals": {"aws:SourceAccount": self.account},
                    "ArnLike": {"aws:SourceArn": agent_space_arn_pattern},
                },
            )
        )

        # Optional: let one role of yours sign chats as the operator role, so a chat your agent
        # starts over A2A shows up in your own web app chat list (deploy.py --chat-as <role ARN>).
        chat_as = self.node.try_get_context("chat-as")
        if chat_as:
            self.operator_role.assume_role_policy.add_statements(
                iam.PolicyStatement(
                    sid="AllowChatAsOperator",
                    effect=iam.Effect.ALLOW,
                    actions=["sts:AssumeRole", "sts:TagSession"],
                    principals=[iam.ArnPrincipal(chat_as)],
                )
            )

        # A generic CfnResource shows the CloudFormation as it is. The typed
        # CfnAgentSpace lags the API, for example on KmsKeyArn.
        self.agent_space = CfnResource(
            self,
            "AgentSpace",
            type="AWS::DevOpsAgent::AgentSpace",
            properties={
                "Name": agent_space_name,
                "Description": "COP404 re:Invent 2026 code talk -- MCP in, A2A both ways",
                "OperatorApp": {"Iam": {"OperatorAppRoleArn": self.operator_role.role_arn}},
            },
        )
        # The service can assume both roles as soon as the space exists.
        self.agent_space.node.add_dependency(self.agent_role)
        self.agent_space.node.add_dependency(self.operator_role)

        # This account is the account that the Agent Space monitors.
        monitor_association = CfnResource(
            self,
            "MonitorAssociation",
            type="AWS::DevOpsAgent::Association",
            properties={
                "AgentSpaceId": self.agent_space.ref,
                "ServiceId": "aws",
                "Configuration": {
                    "Aws": {
                        "AssumableRoleArn": self.agent_role.role_arn,
                        "AccountId": self.account,
                        "AccountType": "monitor",
                        "Resources": [],
                    }
                },
            },
        )
        monitor_association.add_resource_dependency(self.agent_space)

        self.agent_space_id = self.agent_space.ref

        CfnOutput(
            self,
            "AgentSpaceId",
            value=self.agent_space.ref,
            description="Agent Space id -- AGENT_SPACE_ID for this chapter and for 02",
        )
        CfnOutput(
            self,
            "OperatorAppRoleArn",
            value=self.operator_role.role_arn,
            description="Operator web app role -- OPERATOR_ROLE_ARN, to sign chats as you",
        )
        CfnOutput(
            self,
            "AgentSpaceArn",
            value=self.agent_space.get_att("Arn").to_string(),
            description="Agent Space ARN",
        )

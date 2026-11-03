"""The specialist stack: the A2A specialist on AgentCore Runtime, and the role that calls it.

    npx aws-cdk deploy COP404-Specialist                         # direct code deployment
    npx aws-cdk deploy COP404-Specialist -c local-build=true     # container, needs Docker

By default the runtime is an AgentCore direct code deployment. prebuild.py puts agent.py
and its arm64 wheels in build/specialist-code, an S3 asset zips and uploads that
directory, and CodeConfiguration points at the object. The container path builds
specialist/Dockerfile instead, for a dependency that a wheel-only zip cannot hold. Both
give the same runtime: ProtocolConfiguration A2A, port 9000, the same agent card.

The stack has no agent card output. register.py reads the URL back with GetAgentCard.
"""

import os

from aws_cdk import CfnOutput, Stack
from aws_cdk import aws_bedrockagentcore as agentcore
from aws_cdk import aws_ecr_assets as ecr_assets
from aws_cdk import aws_iam as iam
from aws_cdk import aws_s3_assets as s3_assets
from constructs import Construct

# The same model as the other chapters.
MODEL_ID = os.environ.get("SPECIALIST_MODEL_ID", "us.anthropic.claude-sonnet-5")

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPECIALIST_SOURCE_DIR = os.path.join(HERE, "specialist")
# Written by prebuild.py, which app.py runs before synth.
STAGED_CODE_DIR = os.path.join(HERE, "build", "specialist-code")

# Must match the Python version prebuild.py cross-installs wheels for.
# Allowed values: PYTHON_3_10 | PYTHON_3_11 | PYTHON_3_12 | PYTHON_3_13 | PYTHON_3_14 | NODE_22
CODE_RUNTIME = "PYTHON_3_12"

# argv-style and relative to the root of the zip, where prebuild.py puts agent.py.
CODE_ENTRY_POINT = ["agent.py"]


class SpecialistStack(Stack):
    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        agent_space_id: str,
        local_build: bool = False,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # The execution role: what the specialist may do while it runs.
        execution_role = iam.Role(
            self,
            "SpecialistExecutionRole",
            assumed_by=iam.ServicePrincipal("bedrock-agentcore.amazonaws.com"),
            description="Execution role for the COP404 A2A specialist agent",
        )
        execution_role.add_to_policy(
            iam.PolicyStatement(
                sid="InvokeModel",
                effect=iam.Effect.ALLOW,
                actions=["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"],
                resources=["*"],
            )
        )

        # Without these the runtime still answers, but writes no logs and gives no
        # warning. AgentCore writes through a resource policy on the log group, hence
        # PutResourcePolicy, scoped to the group of this runtime.
        execution_role.add_to_policy(
            iam.PolicyStatement(
                sid="CloudWatchLogGroups",
                effect=iam.Effect.ALLOW,
                actions=[
                    "logs:CreateLogGroup",
                    "logs:DescribeLogGroups",
                    "logs:DescribeLogStreams",
                ],
                resources=[
                    f"arn:aws:logs:{self.region}:{self.account}:log-group:/aws/bedrock-agentcore/runtimes/*",
                    f"arn:aws:logs:{self.region}:{self.account}:log-group:*",
                ],
            )
        )
        execution_role.add_to_policy(
            iam.PolicyStatement(
                sid="CloudWatchLogStreams",
                effect=iam.Effect.ALLOW,
                actions=["logs:CreateLogStream", "logs:PutLogEvents"],
                resources=[
                    f"arn:aws:logs:{self.region}:{self.account}:log-group:/aws/bedrock-agentcore/runtimes/*:log-stream:*"
                ],
            )
        )
        execution_role.add_to_policy(
            iam.PolicyStatement(
                sid="CloudWatchLogResourcePolicy",
                effect=iam.Effect.ALLOW,
                actions=["logs:PutResourcePolicy"],
                resources=[
                    f"arn:aws:logs:{self.region}:{self.account}:log-group:/aws/bedrock-agentcore/runtimes/cop404_deployment_topology_specialist-*"
                ],
            )
        )

        if local_build:
            artifact = self._container_artifact(execution_role)
        else:
            artifact = self._code_artifact(execution_role)

        # protocol_configuration="A2A" makes the runtime serve its agent card at
        # /.well-known/agent-card.json. An AGENT_PROTOCOL environment variable does not.
        runtime = agentcore.CfnRuntime(
            self,
            "SpecialistRuntime",
            agent_runtime_name="cop404_deployment_topology_specialist",
            description="COP404 demo -- deployment topology specialist, callable over A2A",
            protocol_configuration="A2A",
            role_arn=execution_role.role_arn,
            agent_runtime_artifact=artifact,
            network_configuration=agentcore.CfnRuntime.NetworkConfigurationProperty(
                network_mode="PUBLIC"
            ),
            environment_variables={"LOG_LEVEL": "INFO", "MODEL_ID": MODEL_ID},
        )

        self.runtime_arn = runtime.attr_agent_runtime_arn

        # The role DevOps Agent assumes to call the specialist. A registered service
        # calls, so the condition is `service/*`, not the `agentspace/*` of the other roles.
        self.invoke_role = iam.Role(
            self,
            "DevOpsAgentInvokeSpecialistRole",
            assumed_by=iam.ServicePrincipal(
                "aidevops.amazonaws.com",
                conditions={
                    "StringEquals": {"aws:SourceAccount": self.account},
                    "ArnLike": {
                        "aws:SourceArn": (
                            f"arn:{self.partition}:aidevops:{self.region}:"
                            f"{self.account}:service/*"
                        )
                    },
                },
            ),
            description="Assumed by AWS DevOps Agent to invoke the COP404 A2A specialist",
        )
        self.invoke_role.add_to_policy(
            iam.PolicyStatement(
                sid="InvokeSpecialistRuntime",
                effect=iam.Effect.ALLOW,
                actions=[
                    "bedrock-agentcore:InvokeAgentRuntime",
                    "bedrock-agentcore:GetAgentCard",
                ],
                resources=[self.runtime_arn, f"{self.runtime_arn}/*"],
            )
        )

        CfnOutput(
            self,
            "SpecialistRuntimeArn",
            value=self.runtime_arn,
            description="SPECIALIST_RUNTIME_ARN for register.py",
        )
        CfnOutput(
            self,
            "SpecialistInvokeRoleArn",
            value=self.invoke_role.role_arn,
            description="SPECIALIST_INVOKE_ROLE_ARN for register.py",
        )
        CfnOutput(
            self,
            "TargetAgentSpaceId",
            value=agent_space_id,
            description="Agent Space this specialist is registered into",
        )
        CfnOutput(
            self,
            "DeploymentMode",
            value="container (--local-build)" if local_build else "direct code deploy (no Docker)",
            description="How the specialist runtime was packaged",
        )

    # Direct code deployment, the default.

    def _code_artifact(
        self, execution_role: iam.Role
    ) -> agentcore.CfnRuntime.AgentRuntimeArtifactProperty:
        """Return the artifact for a direct code deployment of build/specialist-code."""
        if not os.path.isdir(STAGED_CODE_DIR):
            raise RuntimeError(
                f"{STAGED_CODE_DIR} does not exist -- run `python prebuild.py` first "
                "(app.py normally does this for you at synth time)"
            )

        # A plain asset: prebuild.py has already installed the wheels, so CDK only zips
        # and uploads. Asset bundling would need Docker.
        code_asset = s3_assets.Asset(self, "SpecialistCode", path=STAGED_CODE_DIR)

        # The runtime reads the zip with its execution role.
        code_asset.grant_read(execution_role)

        # `prefix` is the object key, not a folder. The key contains the content hash,
        # so a code change gives a new key and a new runtime version.
        return agentcore.CfnRuntime.AgentRuntimeArtifactProperty(
            code_configuration=agentcore.CfnRuntime.CodeConfigurationProperty(
                code=agentcore.CfnRuntime.CodeProperty(
                    s3=agentcore.CfnRuntime.S3LocationProperty(
                        bucket=code_asset.s3_bucket_name,
                        prefix=code_asset.s3_object_key,
                        version_id=None,
                    )
                ),
                entry_point=CODE_ENTRY_POINT,
                runtime=CODE_RUNTIME,
            )
        )

    # The container build, with -c local-build=true.

    def _container_artifact(
        self, execution_role: iam.Role
    ) -> agentcore.CfnRuntime.AgentRuntimeArtifactProperty:
        """Return the artifact for a container built from specialist/Dockerfile."""
        # AgentCore Runtime runs arm64 containers, so the platform is pinned here and in
        # the Dockerfile. This path needs a local Docker daemon.
        image = ecr_assets.DockerImageAsset(
            self,
            "SpecialistImage",
            directory=SPECIALIST_SOURCE_DIR,
            platform=ecr_assets.Platform.LINUX_ARM64,
        )
        image.repository.grant_pull(execution_role)
        return agentcore.CfnRuntime.AgentRuntimeArtifactProperty(
            container_configuration=agentcore.CfnRuntime.ContainerConfigurationProperty(
                container_uri=image.image_uri
            )
        )

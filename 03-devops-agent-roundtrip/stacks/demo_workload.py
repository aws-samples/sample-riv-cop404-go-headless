"""Use case A: checkout-service in prod-us-east-1, a real ECS service that is broken on purpose.

    npx aws-cdk deploy COP404-DemoWorkload -c demo-workload=true -c pool-size=50 -c health-path=/
    npx aws-cdk deploy COP404-DemoWorkload -c demo-workload=true -c health-path=/
    npx aws-cdk deploy COP404-DemoWorkload -c demo-workload=true
    npx aws-cdk destroy COP404-DemoWorkload -c demo-workload=true

Run the three deploys in that order. The first stands the service up healthy with a
connection pool of 50. The second changes the pool to 5, which is a second task
definition revision with a real timestamp. The third points the target group health check
at /health, which nginx answers with 404, so the targets go unhealthy and both alarms
fire. CloudFormation waits for an ECS service to stabilise, so do not deploy the broken
state first. The health check is the only change in step 3 because it leaves the ECS
service untouched.

The stack makes the specialist's registry true in prod-us-east-1, the us-east-1 stage: an ECS
Fargate service named checkout-service behind an ALB, tagged with its owner and stage,
and its dependencies as named Lambda functions.

An ALB routes to its targets even when all of them are unhealthy, so the ECS target
group alone gives UnHealthyHostCount but no ELB 5xx. A rule sends /checkout* to a target
group with no targets, where the ALB answers 503 itself.

No NAT gateway: public subnets with public IPs, the smallest Fargate size, one task.
"""

from aws_cdk import CfnOutput, Duration, RemovalPolicy, Stack, Tags
from aws_cdk import aws_cloudwatch as cloudwatch
from aws_cdk import aws_ec2 as ec2
from aws_cdk import aws_ecs as ecs
from aws_cdk import aws_elasticloadbalancingv2 as elbv2
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_logs as logs
from constructs import Construct

SERVICE_NAME = "checkout-service"
OWNER = "team-checkout"
# Every name, tag and alarm uses the stage, which is named for its Region, us-east-1.
STAGE = "prod-us-east-1"

# A public image, so the deploy builds nothing and needs no Docker.
IMAGE = "public.ecr.aws/docker/library/nginx:alpine"

# The change under investigation is 50 -> 5. Step 1 deploys -c pool-size=50.
CONNECTION_POOL_SIZE = "5"

# nginx:alpine has no /health, so the targets never go healthy. -c health-path=/ is healthy.
BROKEN_HEALTH_PATH = "/health"

# The dependencies of checkout-service, as trivial Lambda functions with these names.
DOWNSTREAM_SERVICES = ["cart-service", "payment-service", "inventory-service"]


class DemoWorkloadStack(Stack):
    """checkout-service in prod-us-east-1, broken on purpose unless health_path is "/"."""

    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        pool_size: str = CONNECTION_POOL_SIZE,
        health_path: str = BROKEN_HEALTH_PATH,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # Two AZs, public subnets only, no NAT.
        vpc = ec2.Vpc(
            self,
            "Vpc",
            max_azs=2,
            nat_gateways=0,
            ip_addresses=ec2.IpAddresses.cidr("10.42.0.0/16"),
            subnet_configuration=[
                ec2.SubnetConfiguration(
                    name="public",
                    subnet_type=ec2.SubnetType.PUBLIC,
                    cidr_mask=24,
                )
            ],
        )

        cluster = ecs.Cluster(
            self,
            "Cluster",
            cluster_name=f"{SERVICE_NAME}-{STAGE}",
            vpc=vpc,
        )

        log_group = logs.LogGroup(
            self,
            "LogGroup",
            log_group_name=f"/ecs/{SERVICE_NAME}-{STAGE}",
            retention=logs.RetentionDays.ONE_WEEK,
            removal_policy=RemovalPolicy.DESTROY,
        )

        task_definition = ecs.FargateTaskDefinition(
            self,
            "TaskDef",
            family=f"{SERVICE_NAME}-{STAGE}",
            cpu=256,
            memory_limit_mib=512,
        )
        task_definition.add_container(
            "checkout",
            container_name=SERVICE_NAME,
            image=ecs.ContainerImage.from_registry(IMAGE),
            port_mappings=[ecs.PortMapping(container_port=80)],
            logging=ecs.LogDrivers.aws_logs(
                stream_prefix=SERVICE_NAME, log_group=log_group
            ),
            environment={
                # The value that the change under investigation set.
                "CONNECTION_POOL_SIZE": pool_size,
                "SERVICE_NAME": SERVICE_NAME,
                "STAGE": STAGE,
                "OWNER": OWNER,
                "DOWNSTREAM_SERVICES": ",".join(DOWNSTREAM_SERVICES),
            },
        )

        alb = elbv2.ApplicationLoadBalancer(
            self,
            "Alb",
            load_balancer_name=f"{SERVICE_NAME}-{STAGE}",
            vpc=vpc,
            internet_facing=True,
            vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PUBLIC),
        )

        service = ecs.FargateService(
            self,
            "Service",
            service_name=SERVICE_NAME,
            cluster=cluster,
            task_definition=task_definition,
            desired_count=1,
            assign_public_ip=True,  # no NAT, so the task pulls the image through the IGW
            vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PUBLIC),
            min_healthy_percent=0,
            # Long, so ECS keeps the unhealthy task instead of replacing it in a loop.
            health_check_grace_period=Duration.hours(2),
        )

        listener = alb.add_listener("Http", port=80, open=True)

        # The default action: the ECS targets, health-checked at health_path.
        target_group = listener.add_targets(
            "Checkout",
            target_group_name=f"{SERVICE_NAME}-{STAGE}",
            port=80,
            protocol=elbv2.ApplicationProtocol.HTTP,
            targets=[service],
            deregistration_delay=Duration.seconds(10),
            health_check=elbv2.HealthCheck(
                path=health_path,
                interval=Duration.seconds(10),
                timeout=Duration.seconds(5),
                healthy_threshold_count=2,
                unhealthy_threshold_count=2,
                healthy_http_codes="200",
            ),
        )

        # /checkout* goes to a target group with no targets, so the ALB answers 503.
        empty_target_group = elbv2.ApplicationTargetGroup(
            self,
            "CheckoutNext",
            # Target group names are at most 32 characters, so "checkout" not the service name.
            target_group_name=f"checkout-next-{STAGE}",
            vpc=vpc,
            port=80,
            protocol=elbv2.ApplicationProtocol.HTTP,
            target_type=elbv2.TargetType.IP,
            health_check=elbv2.HealthCheck(
                path="/",
                interval=Duration.seconds(30),
            ),
        )
        listener.add_action(
            "CheckoutPath",
            priority=10,
            conditions=[elbv2.ListenerCondition.path_patterns(["/checkout*"])],
            action=elbv2.ListenerAction.forward([empty_target_group]),
        )

        five_xx_alarm = cloudwatch.Alarm(
            self,
            "FiveXxAlarm",
            alarm_name=f"{SERVICE_NAME}-{STAGE}-5xx",
            alarm_description=(
                f"{SERVICE_NAME} ({STAGE}) is returning 5xx at the load balancer. The "
                "ALB generates these itself when it has no target to route to, so "
                "treat this as customer-visible checkout failure, not a blip. Owner: "
                f"{OWNER}. Check target health on the {SERVICE_NAME}-{STAGE} target "
                "group and the most recent ECS deployment first; roll back via the "
                "pipeline rather than hand-editing the task definition."
            ),
            metric=alb.metrics.http_code_elb(
                elbv2.HttpCodeElb.ELB_5XX_COUNT,
                period=Duration.minutes(1),
                statistic="Sum",
            ),
            threshold=1,
            evaluation_periods=1,
            comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
            treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING,
        )

        unhealthy_alarm = cloudwatch.Alarm(
            self,
            "UnhealthyHostsAlarm",
            alarm_name=f"{SERVICE_NAME}-{STAGE}-unhealthy-hosts",
            alarm_description=(
                f"One or more {SERVICE_NAME} ({STAGE}) tasks are failing the ALB health "
                "check and have been taken out of rotation. If this is the whole fleet, "
                f"checkout is down. Owner: {OWNER}. Correlate against the most recent "
                "ECS deployment on the checkout-service-prod-us-east-1 cluster before "
                "touching anything."
            ),
            metric=target_group.metrics.unhealthy_host_count(
                period=Duration.minutes(1),
                statistic="Maximum",
            ),
            threshold=1,
            evaluation_periods=1,
            comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
            treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING,
        )

        # Dependencies to find by name and tag. Never invoked, not in the VPC.
        for downstream in DOWNSTREAM_SERVICES:
            fn = lambda_.Function(
                self,
                f"Downstream{downstream.title().replace('-', '')}",
                function_name=downstream,
                runtime=lambda_.Runtime.PYTHON_3_12,
                handler="index.handler",
                timeout=Duration.seconds(5),
                memory_size=128,
                code=lambda_.Code.from_inline(
                    "def handler(event, context):\n"
                    f"    return {{'service': '{downstream}', 'stage': '{STAGE}', 'ok': True}}\n"
                ),
                description=f"{downstream} ({STAGE}) -- downstream dependency of {SERVICE_NAME}",
            )
            Tags.of(fn).add("Service", downstream)

        # On the stack, so every resource that takes tags carries them.
        Tags.of(self).add("Service", SERVICE_NAME)
        Tags.of(self).add("Owner", OWNER)
        Tags.of(self).add("Stage", STAGE)

        CfnOutput(self, "AlbDnsName", value=alb.load_balancer_dns_name)
        CfnOutput(self, "AlbArn", value=alb.load_balancer_arn)
        CfnOutput(self, "ClusterName", value=cluster.cluster_name)
        CfnOutput(self, "ServiceName", value=service.service_name)
        CfnOutput(self, "TargetGroupArn", value=target_group.target_group_arn)
        CfnOutput(self, "FiveXxAlarmName", value=five_xx_alarm.alarm_name)
        CfnOutput(self, "UnhealthyHostsAlarmName", value=unhealthy_alarm.alarm_name)
        CfnOutput(self, "HealthCheckPath", value=health_path)
        CfnOutput(self, "ConnectionPoolSize", value=pool_size)
        CfnOutput(
            self,
            "FiveHundredThreeUrl",
            value=f"http://{alb.load_balancer_dns_name}/checkout",
        )

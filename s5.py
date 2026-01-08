#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import pandas as pd
import numpy as np
import efinance as ef
import warnings
import time
import sys
from datetime import datetime

# 忽略所有警告
warnings.filterwarnings("ignore")
# 关闭链式赋值警告
pd.options.mode.chained_assignment = None  # 默认是 'warn'


def load_grid_config(filename='grid_config.csv'):
    """
    从CSV文件加载网格配置

    Args:
        filename (str): 网格配置文件路径

    Returns:
        DataFrame: 包含网格配置的数据框
    """
    try:
        grid_df = pd.read_csv(filename)

        # 转换已买入价格列表
        grid_df['已买入价格列表'] = grid_df['已买入价格列表'].apply(
            lambda x: [float(price.strip()) for price in str(x).strip('"').split(',')] if pd.notna(x) and x != '' and x != 'nan' else []
        )

        # 转换已买入数量列表
        grid_df['已买入数量列表'] = grid_df['已买入数量列表'].apply(
            lambda x: [int(quantity.strip()) for quantity in str(x).strip('"').split(',')] if pd.notna(x) and x != '' and x != 'nan' else []
        )

        # 转换网格系数列表
        grid_df['网格系数列表'] = grid_df['网格系数列表'].apply(
            lambda x: [float(coef.strip()) for coef in str(x).strip('"').split(',')]
        )

        # 基于基准价格和网格系数计算网格价格
        def calculate_grid_prices(row):
            base_price = row['基准价格']
            grid_coefficients = row['网格系数列表']
            return [base_price * coef for coef in grid_coefficients]

        grid_df['网格价格列表'] = grid_df.apply(calculate_grid_prices, axis=1)

        return grid_df
    except FileNotFoundError:
        print(f"错误: 找不到网格配置文件 {filename}")
        print("请确保 grid_config.csv 文件存在")
        sys.exit(1)
    except Exception as e:
        print(f"读取网格配置文件时出错: {e}")
        print(f"错误详情: {str(e)}")
        sys.exit(1)


def get_current_price(stock_code):
    """
    获取股票当前价格

    Args:
        stock_code (str): 股票代码

    Returns:
        float: 当前价格
    """
    try:
        # 获取最新一个交易日的分钟级别股票行情数据
        df = ef.stock.get_quote_history(stock_code, klt=1)
        return float(df[-1:]['收盘'].iloc[0])
    except Exception as e:
        print(f"获取股票 {stock_code} 价格时出错: {e}")
        return None


def check_buy_signal(current_price, grid_prices, bought_prices, base_price, threshold=1.02):
    """
    检查买入信号

    Args:
        current_price (float): 当前价格
        grid_prices (list): 网格价格列表
        bought_prices (list): 已买入价格列表
        base_price (float): 基准价格
        threshold (float): 触发阈值

    Returns:
        tuple: (是否触发买入信号, 下一个买入价格)
    """
    # 如果没有买入记录，使用基准价*网格最大系数作为买入价格
    if not bought_prices or len(bought_prices) == 0:
        next_buy_price = max(grid_prices)
    else:
        # 找出已买入价格的最小值
        min_bought_price = min(bought_prices)

        # 找出未买入的网格价格（低于最小买入价的）
        unbuyed_grids = [price for price in grid_prices if price < min_bought_price]

        if not unbuyed_grids:
            return False, None

        # 找出最高的未买入网格
        next_buy_price = max(unbuyed_grids)

    # 检查当前价格是否低于目标价格的threshold倍
    if current_price <= next_buy_price * threshold:
        return True, next_buy_price

    return False, next_buy_price


def check_sell_signal(current_price, grid_prices, bought_prices, threshold=0.98):
    """
    检查卖出信号

    Args:
        current_price (float): 当前价格
        grid_prices (list): 网格价格列表
        bought_prices (list): 已买入价格列表
        threshold (float): 触发阈值

    Returns:
        tuple: (是否触发卖出信号, 下一个卖出价格)
    """
    # 找出已买入价格的最小值
    min_bought_price = min(bought_prices)

    # 找出已买入的网格价格（高于最小买入价的）
    bought_grids = [price for price in grid_prices if price > min_bought_price]

    if not bought_grids:
        return False, None

    # 找出最低的已买入网格
    next_sell_price = min(bought_grids)

    # 检查当前价格是否高于目标价格的threshold倍
    if current_price >= next_sell_price * threshold:
        return True, next_sell_price

    return False, next_sell_price


def monitor_grid_trading(grid_config, interval=60):
    """
    监控网格交易

    Args:
        grid_config (DataFrame): 网格配置
        interval (int): 监控间隔（秒）
    """
    print("开始网格交易监控...")
    print(f"监控 {len(grid_config)} 只股票")
    print(f"监控间隔: {interval} 秒")
    print("=" * 60)

    try:
        while True:
            current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            print(f"\n[{current_time}] 开始新一轮监控")

            buy_signals = []
            sell_signals = []

            for _, row in grid_config.iterrows():
                stock_code = str(row['股票代码'])
                stock_name = row['股票名称']
                bought_prices = row['已买入价格列表']
                grid_prices = row['网格价格列表']

                # 获取当前价格
                current_price = get_current_price(stock_code)
                if current_price is None:
                    continue

                # 检查买入信号
                buy_trigger, next_buy_price = check_buy_signal(
                    current_price, grid_prices, bought_prices, base_price
                )

                # 检查卖出信号
                sell_trigger, next_sell_price = check_sell_signal(
                    current_price, grid_prices, bought_prices
                )

                # 记录信号
                if buy_trigger:
                    buy_signals.append({
                        '股票代码': stock_code,
                        '股票名称': stock_name,
                        '当前价格': current_price,
                        '目标买入价': next_buy_price,
                        '买入阈值': next_buy_price * 1.02,
                        '已买入价格': min(bought_prices)
                    })

                if sell_trigger:
                    sell_signals.append({
                        '股票代码': stock_code,
                        '股票名称': stock_name,
                        '当前价格': current_price,
                        '目标卖出价': next_sell_price,
                        '卖出阈值': next_sell_price * 0.98,
                        '已买入价格': min(bought_prices)
                    })

            # 输出买入信号
            if buy_signals:
                print("\n🚨 买入信号提醒:")
                for signal in buy_signals:
                    print(f"  {signal['股票名称']}({signal['股票代码']}):")
                    print(f"    当前价格: {signal['当前价格']:.4f}")
                    print(f"    已买入价: {signal['已买入价格']:.4f}")
                    print(f"    目标买入价: {signal['目标买入价']:.4f}")
                    print(f"    触发阈值: {signal['买入阈值']:.4f}")

            # 输出卖出信号
            if sell_signals:
                print("\n💰 卖出信号提醒:")
                for signal in sell_signals:
                    print(f"  {signal['股票名称']}({signal['股票代码']}):")
                    print(f"    当前价格: {signal['当前价格']:.4f}")
                    print(f"    已买入价: {signal['已买入价格']:.4f}")
                    print(f"    目标卖出价: {signal['目标卖出价']:.4f}")
                    print(f"    触发阈值: {signal['卖出阈值']:.4f}")

            # 如果没有信号，输出无信号信息
            if not buy_signals and not sell_signals:
                print("\n✅ 当前无买入或卖出信号")

            # 等待下一个监控周期
            print(f"\n等待 {interval} 秒后继续监控...")
            time.sleep(interval)

    except KeyboardInterrupt:
        print("\n\n🛑 用户中断监控，程序退出")
    except Exception as e:
        print(f"\n❌ 监控过程中出现错误: {e}")
        print("程序退出")


def analyze_grid_opportunities(grid_config):
    """
    分析网格交易机会

    Args:
        grid_config (DataFrame): 网格配置

    Returns:
        DataFrame: 包含分析结果的数据框
    """
    print("分析网格交易机会...")

    opportunities = []

    for _, row in grid_config.iterrows():
        stock_code = str(row['股票代码'])
        stock_name = row['股票名称']
        bought_prices = row['已买入价格列表']
        grid_prices = row['网格价格列表']
        base_price = row['基准价格']

        # 获取当前价格
        current_price = get_current_price(stock_code)
        if current_price is None:
            continue

        # 如果没有买入记录，使用基准价*网格最大系数作为买入价格
        if not bought_prices or len(bought_prices) == 0:
            next_buy_price = max(grid_prices)
            buy_distance = (current_price - next_buy_price) / next_buy_price * 100
            buy_trigger_price = next_buy_price * 1.02
            buy_chance = "高" if current_price <= buy_trigger_price else "低"
            min_bought_price = base_price  # 没有买入时，使用基准价作为参考
            bought_grids = []  # 没有买入时，已买入网格为空
        else:
            # 找出已买入价格的最小值
            min_bought_price = min(bought_prices)

            # 计算未买入网格和已买入网格
            unbuyed_grids = [price for price in grid_prices if price < min_bought_price]
            bought_grids = [price for price in grid_prices if price > min_bought_price]

            # 计算机会
            if unbuyed_grids:
                next_buy_price = max(unbuyed_grids)
                buy_distance = (current_price - next_buy_price) / next_buy_price * 100
                buy_trigger_price = next_buy_price * 1.02
                buy_chance = "高" if current_price <= buy_trigger_price else "低"
            else:
                next_buy_price = None
                buy_distance = None
                buy_trigger_price = None
                buy_chance = "无"

        if bought_grids:
            next_sell_price = min(bought_grids)
            sell_distance = (next_sell_price - current_price) / current_price * 100
            sell_trigger_price = next_sell_price * 0.98
            sell_chance = "高" if current_price >= sell_trigger_price else "低"
        else:
            next_sell_price = None
            sell_distance = None
            sell_trigger_price = None
            sell_chance = "无"

        opportunities.append({
            '股票代码': stock_code,
            '股票名称': stock_name,
            '当前价格': current_price,
            '基准价格': base_price,
            '已买入价': min_bought_price,
            '下一个买入价': next_buy_price,
            '买入距离': f"{buy_distance:.1f}%" if buy_distance is not None else "N/A",
            '买入机会': buy_chance,
            '下一个卖出价': next_sell_price,
            '卖出距离': f"{sell_distance:.1f}%" if sell_distance is not None else "N/A",
            '卖出机会': sell_chance
        })

    return pd.DataFrame(opportunities)


def main(monitor_mode=True, interval=60):
    """
    主函数

    Args:
        monitor_mode (bool): 是否启用监控模式
        interval (int): 监控间隔（秒）
    """
    # 加载网格配置
    grid_config = load_grid_config()

    if monitor_mode:
        # 监控模式
        print("网格交易监控程序启动")
        monitor_grid_trading(grid_config, interval)
    else:
        # 分析模式
        print("网格交易机会分析")
        opportunities = analyze_grid_opportunities(grid_config)

        if opportunities.empty:
            print("没有找到可分析的网格机会")
            return

        print(f"\n分析完成，共找到 {len(opportunities)} 只股票的机会")
        print("\n" + "=" * 100)
        print(opportunities.to_string(index=False))
        print("=" * 100)

        # 保存分析结果
        opportunities.to_csv('grid_analysis_result.csv', index=False)
        print("\n分析结果已保存到 grid_analysis_result.csv")

        # 显示高机会股票
        high_chance = opportunities[
            (opportunities['买入机会'] == '高') |
            (opportunities['卖出机会'] == '高')
        ]

        if not high_chance.empty:
            print(f"\n🎯 高机会股票 ({len(high_chance)} 只):")
            for _, row in high_chance.iterrows():
                print(f"  {row['股票名称']}({row['股票代码']}):")
                if row['买入机会'] == '高':
                    print(f"    📈 买入机会: 当前价 {row['当前价格']:.4f} 接近 {row['下一个买入价']:.4f}")
                if row['卖出机会'] == '高':
                    print(f"    💰 卖出机会: 当前价 {row['当前价格']:.4f} 接近 {row['下一个卖出价']:.4f}")


def show_usage():
    """显示使用说明"""
    print("网格交易程序使用说明:")
    print("  python s5.py                    # 启动监控模式（默认）")
    print("  python s5.py --analyze          # 执行一次机会分析")
    print("  python s5.py --monitor          # 启动监控模式")
    print("  python s5.py --help             # 显示帮助")
    print("\n配置文件:")
    print("  grid_config.csv - 网格配置文件（必需）")
    print("  包含列: 股票代码,股票名称,已买入价格,已买入数量,网格价格列表")


if __name__ == "__main__":
    import sys

    # 检查命令行参数
    monitor_mode = True
    interval = 60

    if len(sys.argv) > 1:
        if sys.argv[1].lower() in ['--help', '-h', 'help']:
            show_usage()
            sys.exit(0)
        elif sys.argv[1].lower() in ['--analyze', 'analyze']:
            monitor_mode = False
        elif sys.argv[1].lower() in ['--monitor', 'monitor']:
            monitor_mode = True
        elif sys.argv[1].lower() in ['--interval', '-i']:
            if len(sys.argv) > 2:
                try:
                    interval = int(sys.argv[2])
                except ValueError:
                    print("错误: 监控间隔必须是整数")
                    sys.exit(1)

    # 执行主程序
    main(monitor_mode=monitor_mode, interval=interval)